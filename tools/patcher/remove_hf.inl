// Inverse of the append-only HFBP merge. Never reconstruct a live container
// from a backup: another mod may have added resources on either side of ours.
bool remove_hf_tracks(ParsedAnimScript& script, const AnimMergeSpec& am) {
    std::unordered_set<std::string> names;
    for (const auto& t : am.added_tracks) {
        if (t.name.find("_mgrblade_") == std::string::npos &&
            t.name.find("_mgrmura_") == std::string::npos) return false;
        names.insert(t.name);
    }
    std::unordered_set<size_t> candidates, keep;
    for (const auto& t : script.tracks) {
        for (const auto& ev : t.events) {
            if (ev.action_idx < 0) continue;
            size_t idx = size_t(ev.action_idx);
            if (idx >= script.actions.size()) return false;
            if (!names.count(t.name)) { keep.insert(idx); continue; }
            for (const auto& ref : am.action_refs)
                if (ref.preferred_orig_idx < 0 && ref.bytes == script.actions[idx])
                    candidates.insert(idx);
        }
    }
    auto& tracks = script.tracks;
    tracks.erase(std::remove_if(tracks.begin(), tracks.end(),
        [&](const ParsedAnimTrack& t) { return names.count(t.name) != 0; }), tracks.end());
    std::vector<int32_t> remap(script.actions.size(), -1);
    size_t dst = 0;
    for (size_t i = 0; i < script.actions.size(); ++i) {
        if (candidates.count(i) && !keep.count(i)) continue;
        remap[i] = int32_t(dst);
        if (dst != i) script.actions[dst] = std::move(script.actions[i]);
        ++dst;
    }
    script.actions.resize(dst);
    for (auto& t : tracks)
        for (auto& ev : t.events)
            if (ev.action_idx >= 0) ev.action_idx = remap[size_t(ev.action_idx)];
    return true;
}

// Only remap the append-only tail. Original game indices stay stable. Leave
// unused bytes in shared sections rather than moving other mods' payloads.
bool remove_hf_logicals(FILE* fi, Rp6ArchiveHeaders& rp, const Rp6PatchSpec& spec) {
    if (spec.added_logicals.empty()) return true;
    std::unordered_set<uint32_t> drop;
    std::unordered_map<uint32_t, std::vector<uint8_t>> cache;
    size_t first = rp.logicals.size();
    for (const auto& add : spec.added_logicals) {
        if (add.name.rfind("mgr_", 0) && add.name.rfind("m_fpp_mgrmura_", 0)) return false;
        auto it = rp.name_to_logical.find(add.name);
        if (it == rp.name_to_logical.end() || !drop.insert(it->second).second) return false;
        first = std::min(first, size_t(it->second));
        const auto& lh = rp.logicals[it->second];
        if ((lh.bitfields & 255) != add.parts.size()) return false;
        for (size_t j = 0; j < add.parts.size(); ++j) {
            const auto& p = add.parts[j];
            std::vector<uint8_t> actual, expected;
            if (!read_rp6_part_cached(fi, rp, lh.first_resource + j, cache, actual) ||
                !zlib_inflate_exact(p.z_data.data(), p.z_data.size(), expected, p.raw_len) ||
                actual != expected) return false;
        }
    }
    size_t ei = rp.logicals[first].first_resource;
    size_t nameOff = rp.names_indices[first];
    if (ei > rp.entries.size() || nameOff >= rp.names_block.size()) return false;
    size_t nextEntry = ei, nextName = nameOff, nextLogical = first;
    std::unordered_set<uint32_t> touched;
    for (size_t i = first; i < rp.logicals.size(); ++i) {
        auto lh = rp.logicals[i];
        const std::string name = rp.logical_name(uint32_t(i));
        const size_t count = lh.bitfields & 255;
        if (lh.first_name_index != i || lh.first_resource != ei || rp.names_indices[i] != nameOff ||
            name.empty() || nameOff + name.size() >= rp.names_block.size() ||
            ei + count > rp.entries.size()) return false;
        nameOff += name.size() + 1;
        const bool erase = drop.count(uint32_t(i)) != 0;
        if (!erase) {
            lh.first_name_index = uint32_t(nextLogical);
            lh.first_resource = uint32_t(nextEntry);
            rp.logicals[nextLogical] = lh;
            rp.names_indices[nextLogical] = uint32_t(nextName);
            std::memcpy(rp.names_block.data() + nextName, name.c_str(), name.size()+1);
            nextName += name.size()+1;
        }
        for (size_t j = 0; j < count; ++j, ++ei) {
            auto e = rp.entries[ei];
            if ((e.bitfields >> 16) != i || e.referenced_resource != 0 ||
                (e.bitfields & 255) >= rp.types.size()) return false;
            if (erase) { touched.insert(e.bitfields & 255); continue; }
            e.bitfields = (e.bitfields & 0xffffu) | (uint32_t(nextLogical) << 16);
            rp.entries[nextEntry++] = e;
        }
        if (!erase) ++nextLogical;
    }
    if (ei != rp.entries.size() || nameOff != rp.names_block.size()) return false;
    rp.names_block.resize(nextName);
    rp.names_indices.resize(nextLogical);
    rp.entries.resize(nextEntry);
    rp.logicals.resize(nextLogical);
    rp.main.phys_res_count = uint32_t(nextEntry);
    rp.main.resource_names_count = rp.main.log_res_count = uint32_t(nextLogical);
    rp.main.resource_names_block_size = uint32_t(nextName);
    for (auto si : touched) {
        std::unordered_set<uint32_t> offsets;
        for (const auto& e : rp.entries)
            if ((e.bitfields & 255) == si) offsets.insert(e.data_offset);
        auto& th = rp.types[si];
        if (offsets.size() > 65535) return false;
        th.resource_count = (th.resource_count & 0xffff0000u) | uint32_t(offsets.size());
    }
    return true;
}
