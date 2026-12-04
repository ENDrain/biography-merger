#!/usr/bin/env python3

import copy, argparse
from slpp import slpp as lua
from deepmerge import Merger

CATALOGS = "AUTOBIOGRAPHER_CATALOGS_CHAR"
EVENTS = "AUTOBIOGRAPHER_EVENTS_CHAR"
GEAR = "AUTOBIOGRAPHER_GEAR_CHAR"
INFO = "AUTOBIOGRAPHER_INFO_CHAR"
LEVELS = "AUTOBIOGRAPHER_LEVELS_CHAR"
NOTES = "AUTOBIOGRAPHER_NOTES_CHAR"
SNAPSHOTS = "AUTOBIOGRAPHER_SNAPSHOTS_CHAR"
TODOS = "AUTOBIOGRAPHER_TODOS_CHAR"
TALES = "AUTOBIOGRAPHER_TALES_CHAR"
TRAVEL = "AUTOBIOGRAPHER_TRAVEL_CHAR"

# Configure deepmerge:
# - Merge dictionaries recursively
# - Append lists together
# - On any conflict (or fallback), overwrite with data_current's value
custom_merger = Merger(
    [
        (dict, ["merge"]),
        (list, ["append"])
    ],
    ["override"],
    ["override"]
)

conflicts = 0

def read_file(filename):
    with open(filename, "r", encoding="utf-8") as f:
        return lua.decode("{" + f.read() + "}")

def merge(filename_previous, filename_current):
    global conflicts

    print(f"Merging '{filename_previous}' (previous) into '{filename_current}' (current)...")

    data_previous = read_file(filename_previous)
    data_current = read_file(filename_current)
    #data_ancestor = read_file(filename_ancestor)

    # Work on deep copies so original datasets remain untouched
    prev = copy.deepcopy(data_previous)
    curr = copy.deepcopy(data_current)
    combined = {}

    # ---------------------------------------------------------
    # 1. CATALOGS: Deep merge, conflicts default to data_current
    # ---------------------------------------------------------
    combined[CATALOGS] = custom_merger.merge(prev[CATALOGS], curr[CATALOGS])

    # ---------------------------------------------------------
    # 2. EVENTS: Deep merge
    # ---------------------------------------------------------
    combined[EVENTS] = custom_merger.merge(prev[EVENTS], curr[EVENTS])

    # ---------------------------------------------------------
    # 3. GEAR: Deep merge "Changes", take "Snapshot" from current,
    #          then deduplicate consecutive identical items per SlotId
    # ---------------------------------------------------------
    combined[GEAR] = {
        "Changes": custom_merger.merge(prev[GEAR]["Changes"], curr[GEAR]["Changes"]),
        "Snapshot": curr[GEAR]["Snapshot"]
    }

    # Handle both list-based and dict-based "Changes" structures safely
    changes_raw = combined[GEAR]["Changes"]
    is_dict_changes = isinstance(changes_raw, dict)
    change_records = list(changes_raw.values()) if is_dict_changes else changes_raw

    # Group records by SlotId
    by_slot = {}
    for record in change_records:
        slot = record["SlotId"]
        by_slot.setdefault(slot, []).append(record)

    deduped_changes = []
    for slot, records in by_slot.items():
        # Sort chronologically by Timestamp to identify consecutive entries
        records.sort(key=lambda r: r["Timestamp"])
        
        filtered_slot = []
        for rec in records:
            # Keep if it's the first record for this slot, or if ItemId changed from the previous one
            if not filtered_slot or filtered_slot[-1]["ItemId"] != rec["ItemId"]:
                filtered_slot.append(rec)
            else:
                conflicts += 1
        deduped_changes.extend(filtered_slot)

    # Sort overall merged changes by Timestamp ascending
    deduped_changes.sort(key=lambda r: r["Timestamp"])
    combined[GEAR]["Changes"] = deduped_changes

    if conflicts:
        print(f"Deduplicated {conflicts} consecutive identical GEAR changes across all SlotIds.")
    conflicts = 0  # Reset for next section

    # ---------------------------------------------------------
    # 3.1. INFO: Take latest
    # ---------------------------------------------------------

    combined[INFO] = curr[INFO]

    # ---------------------------------------------------------
    # 4. LEVELS: Deep merge, then calculate missing TimePlayedThisLevel
    # ---------------------------------------------------------
    prev_levels = prev[LEVELS]
    curr_levels = curr[LEVELS]
    target_is_list = isinstance(curr_levels, list)

    # Convert both to 1-based dictionaries temporarily for a safe merge
    prev_as_dict = {i + 1: v for i, v in enumerate(prev_levels)} if isinstance(prev_levels, list) else prev_levels
    curr_as_dict = {i + 1: v for i, v in enumerate(curr_levels)} if isinstance(curr_levels, list) else curr_levels

    merged_dict = custom_merger.merge(prev_as_dict, curr_as_dict)
    sorted_keys = sorted(merged_dict.keys(), key=int)

    for i, lvl_key in enumerate(sorted_keys):
        lvl_data = merged_dict[lvl_key]
        if not isinstance(lvl_data, dict):
            continue

        total_time_played_at_ding = lvl_data.get("TotalTimePlayedAtDing")
        if not lvl_data.get("TimePlayedThisLevel") and total_time_played_at_ding is not None:
            if i + 1 < len(sorted_keys):
                conflicts += 1

                next_lvl_data = merged_dict[sorted_keys[i + 1]]
                if isinstance(next_lvl_data, dict):
                    curr_ding = total_time_played_at_ding
                    next_ding = next_lvl_data.get("TotalTimePlayedAtDing")
                    if curr_ding is not None and next_ding is not None:
                        lvl_data["TimePlayedThisLevel"] = next_ding - curr_ding
                    else: 
                        print(f"Warning: Cannot calculate TimePlayedThisLevel for level {i} due to missing or invalid TotalTimePlayedAtDing values.")

    # Write back to combined[LEVELS] in the exact same style (list or dict)
    if target_is_list:
        combined[LEVELS] = [merged_dict[k] for k in sorted_keys]
    else:
        combined[LEVELS] = {k: merged_dict[k] for k in sorted_keys}

    if conflicts:
        print(f"Found {conflicts} missing TimePlayedThisLevel values.")
    conflicts = 0  # Reset for next section

    # ---------------------------------------------------------
    # 4.1. Notes: Deep merge
    # ---------------------------------------------------------

    combined[NOTES] = custom_merger.merge(prev[NOTES], curr[NOTES])

    # ---------------------------------------------------------
    # 5. SNAPSHOTS: Deep merge
    # ---------------------------------------------------------
    combined[SNAPSHOTS] = custom_merger.merge(prev[SNAPSHOTS], curr[SNAPSHOTS])

    # ---------------------------------------------------------
    # 5.1. TODOs: Deep merge
    # ---------------------------------------------------------

    combined[TODOS] = custom_merger.merge(prev[TODOS], curr[TODOS])

    # ---------------------------------------------------------
    # 5.2. TALES: Deep merge
    # ---------------------------------------------------------

    combined[TALES] = custom_merger.merge(prev[TALES], curr[TALES])

    # ---------------------------------------------------------
    # 6. TRAVEL: Deep merge if Version matches, sort Segments by StartTime
    # ---------------------------------------------------------
    if prev[TRAVEL].get("Version") == curr[TRAVEL].get("Version"):
        combined[TRAVEL] = custom_merger.merge(prev[TRAVEL], curr[TRAVEL])
    else:
        # Fallback to data_current if versions do not match
        combined[TRAVEL] = curr[TRAVEL]

    if "Segments" in combined[TRAVEL]:
        segments = combined[TRAVEL]["Segments"]
        if isinstance(segments, dict):
            segments = list(segments.values())
        combined[TRAVEL]["Segments"] = sorted(segments, key=lambda s: s["StartTime"])

    assert combined[GEAR]["Snapshot"] == data_current[GEAR]["Snapshot"], "Sanity check failed: gear snapshot does not match latest data!"
    print("Sanity check passed: gear snapshot matches latest data.")

    with open("merged_biography.lua", "w", encoding="utf-8") as f:
        f.write("\n")
        for var_name, table_data in combined.items():
            # Strip any accidental trailing spaces from the variable name
            clean_name = var_name.strip()
            
            # Encode just the inner table for this specific global variable
            encoded_table = lua.encode(table_data)
            
            # Write as: VAR_NAME = { ... } with a blank line after, no trailing comma
            f.write(f"{clean_name} = {encoded_table}\n")

def main():
    parser = argparse.ArgumentParser(description="Merge two files.")
    parser.add_argument("previous_file", nargs="?", help="Path to the previous file")
    parser.add_argument("current_file", nargs="?", help="Path to the current file")
    args = parser.parse_args()

    if args.previous_file and args.current_file:
        merge(args.previous_file, args.current_file)
        return

    if args.previous_file or args.current_file:
        parser.error("provide both file paths, or neither to use interactive mode")

    while True:
        filename_previous = input("Previous file path (or 'q' to quit): ").strip()
        if filename_previous.lower() == "q":
            break

        filename_current = input("Current file path (or 'q' to quit): ").strip()
        if filename_current.lower() == "q":
            break

        merge(filename_previous, filename_current)

if __name__ == "__main__":
    main()