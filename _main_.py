#!/usr/bin/env python3

import copy, argparse
from slpp import slpp as lua
from deepmerge import Merger
from enum import IntFlag

CATALOGS = "AUTOBIOGRAPHER_CATALOGS_CHAR"   #1
EVENTS = "AUTOBIOGRAPHER_EVENTS_CHAR"       #2
GEAR = "AUTOBIOGRAPHER_GEAR_CHAR"           #3
INFO = "AUTOBIOGRAPHER_INFO_CHAR"           #4
LEVELS = "AUTOBIOGRAPHER_LEVELS_CHAR"       #5
NOTES = "AUTOBIOGRAPHER_NOTES_CHAR"         #6
SNAPSHOTS = "AUTOBIOGRAPHER_SNAPSHOTS_CHAR" #7
TODOS = "AUTOBIOGRAPHER_TODOS_CHAR"         #8
TALES = "AUTOBIOGRAPHER_TALES_CHAR"         #9
TRAVEL = "AUTOBIOGRAPHER_TRAVEL_CHAR"       #10

class Exclude(IntFlag):
    CATALOGS  = 0x1
    EVENTS    = 0x01
    GEAR      = 0x001
    INFO      = 0x0001
    LEVELS    = 0x00001
    NOTES     = 0x000001
    SNAPSHOTS = 0x0000001
    TODOS     = 0x00000001
    TALES     = 0x000000001
    TRAVEL    = 0x0000000001

# Configure deepmerge:
# - Merge dictionaries recursively
# - Dedupe and append lists together
# - On any conflict (or fallback), overwrite with data_current's value
def append_unique_list(merger, path, base, nxt):
    clean_base = []
    duplicates = 0

    for item in base + nxt:
        if item not in clean_base:
            clean_base.append(item)
        #else:
        #    duplicates += 1

    #if duplicates:
        #print(f"List {path} merge: dropped {duplicates} duplicates")

    return clean_base

custom_merger = Merger(
    [
        (dict, ["merge"]),
        (list, append_unique_list)
    ],
    ["override"],
    ["override"]
)

#
# File reading helper
#
def read_file(filename):
    with open(filename, "r", encoding="utf-8") as f:
        return lua.decode("{" + f.read() + "}")

#
# File writing helper
#
def write_file(data):
    with open("merged_biography.lua", "w", encoding="utf-8") as f:
        f.write("\n")
        for var_name, table_data in data.items():
            # Strip any accidental trailing spaces from the variable name
            clean_name = var_name.strip()
            
            # Encode just the inner table for this specific global variable
            encoded_table = lua.encode(table_data)
            
            # Write as: VAR_NAME = { ... } with a blank line after, no trailing comma
            f.write(f"{clean_name} = {encoded_table}\n")

# ---------------------------------------------------------
# 3. GEAR: Deep merge "Changes", take "Snapshot" from current,
#          then deduplicate consecutive identical items per SlotId
# ---------------------------------------------------------
def merge_gear(prev, curr, verbose):
    combined = {}
    conflicts = 0

    combined = {
        "Changes": custom_merger.merge(prev[GEAR]["Changes"], curr[GEAR]["Changes"]),
        "Snapshot": curr[GEAR]["Snapshot"]
    }

    change_records = combined["Changes"]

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
    combined["Changes"] = deduped_changes

    if conflicts: print(f"Deduplicated {conflicts} gear changes.")

    if verbose:
        try: print(f"Merging GEAR changes: {len(prev[GEAR]['Changes'])} records from left, {len(curr[GEAR]['Changes'])} recods from right, joined into {len(combined['Changes'])} records")
        except Exception: pass

    return combined

# ---------------------------------------------------------
# 5. LEVELS: Deep merge, then calculate missing TimePlayedThisLevel
# ---------------------------------------------------------
def merge_levels(prev, curr, verbose):
    combined = {}

    target_type = type(curr[LEVELS])

    prev_levels = {i + 1: v for i, v in enumerate(prev[LEVELS])} if isinstance(prev[LEVELS], list) else prev[LEVELS]
    curr_levels = {i + 1: v for i, v in enumerate(curr[LEVELS])} if isinstance(curr[LEVELS], list) else curr[LEVELS]

    combined = custom_merger.merge(prev_levels, curr_levels)
    sorted_keys = sorted(combined.keys(), key = int)

    for i, lvl in enumerate(sorted_keys):
        lvl_data = combined[lvl]

        curr_ding = lvl_data.get("TotalTimePlayedAtDing")
        if not lvl_data.get("TimePlayedThisLevel") and curr_ding is not None:
            if i + 1 < len(sorted_keys):
                next_lvl_data = combined[lvl+1]

                next_ding = next_lvl_data.get("TotalTimePlayedAtDing")
                if curr_ding is not None and next_ding is not None and next_ding > curr_ding:
                    print(f"Restored missing TimePlayedThisLevel for level {lvl}")
                    lvl_data["TimePlayedThisLevel"] = next_ding - curr_ding
                else: 
                    print(f"Warning: Cannot calculate TimePlayedThisLevel for level {lvl} due to missing or invalid TotalTimePlayedAtDing values.")

    if isinstance(target_type, list): combined = [combined[k] for k in combined]

    if verbose:
        try: print(f"Merging LEVELS: {len(prev_levels)} records from left, {len(curr_levels)} recods from right, joined into {len(combined)} records")
        except Exception: pass

    return combined

# ---------------------------------------------------------
# 10. TRAVEL: Deep merge if Version matches, sort Segments by StartTime
# ---------------------------------------------------------
def merge_travel(prev, curr, verbose):
    combined = {}

    if prev[TRAVEL].get("Version") == curr[TRAVEL].get("Version"):
        combined = custom_merger.merge(prev[TRAVEL], curr[TRAVEL])
    else: combined = curr[TRAVEL]

    if "Segments" in combined: combined["Segments"] = sorted(combined["Segments"], key=lambda s: s["StartTime"])

    if verbose:
        try: print(f"Merging TRAVEL segments: {len(prev[TRAVEL]['Segments'])} records from left, {len(curr[TRAVEL]['Segments'])} recods from right, joined into {len(combined['Segments'])} records")
        except Exception: pass

    return combined

#
# Build exclusion flags from args
#
def build_flags(exclude_list):
    flags = 0

    for item in exclude_list:
        flags += 0x1111111111 if item == "ALL" else 0
        flags += Exclude.CATALOGS if item == "CATALOG" else 0
        flags += Exclude.EVENTS if item == "EVENTS" else 0
        flags += Exclude.GEAR if item == "GEAR" else 0
        flags += Exclude.INFO if item == "INFO" else 0
        flags += Exclude.LEVELS if item == "LEVELS" else 0
        flags += Exclude.NOTES if item == "notes" else 0
        flags += Exclude.SNAPSHOTS if item == "SNAPSHOTS" else 0
        flags += Exclude.TALES if item == "TALES" else 0
        flags += Exclude.TODOS if item == "TODOS" else 0
        flags += Exclude.TRAVEL if item == "TRAVEL" else 0

    return flags

#
# Find mismatching entries and IDs in CATALOGS["ItemCatalog"]
#
def find_mismatch(data: dict, term: str):
    errors = 0
    data_keys = list(data.keys())
    for i, k in enumerate(data):
        entry = data_keys[i]
        id = data[k]["Id"]
        if not id == entry:
            print(f"Item ID mismatsh: Entry {entry}, ID {id}")
            errors += 1
    if not errors: print (f"No errors in [{term}] found")

#
# Diff key across dictionaries
#
def diff_key(anc: dict, prev: dict, curr: dict, term: str):
    added_by_prev = prev.keys() - anc.keys()
    added_by_curr = curr.keys() - anc.keys()
    added_by_both = added_by_prev & added_by_curr
    matching = len(added_by_both)

    print(f"Comparing {term} with common ancestor:\n{len(added_by_prev)} keys added by previous\n{len(added_by_curr)} keys added by current")
    print(f"{matching} matching keys", end = "")
    if matching >0 :
        print(f", including:\n{added_by_both}") 
    else:
        print("")

#
# Main merging function
#
def merge(filename_previous: str, filename_current: str, filename_ancestor: str = None, exclude_list: str = None, dry = False, verbose = False):
    print(f"Merging '{filename_previous}' (previous) into '{filename_current}' (current)...")

    flags = build_flags(exclude_list) if exclude_list else 0
    data_previous = read_file(filename_previous)
    data_current = read_file(filename_current)
    if (filename_ancestor):
        data_ancestor = read_file(filename_ancestor)

    combined = {}

    # ---------------------------------------------------------
    # 1. CATALOGS: Deep merge, conflicts default to data_current
    # ---------------------------------------------------------
    combined[CATALOGS] = custom_merger.merge(data_previous[CATALOGS], data_current[CATALOGS]) if not flags & Exclude.CATALOGS else data_current[CATALOGS]
    if verbose:
        print("Merging CATALOGS:")
        for k in combined[CATALOGS]:
            try: print(f"[{k}]: {len(data_previous[CATALOGS][k])} records from left, {len(data_current[CATALOGS][k])} recods from right, joined into {len(combined[CATALOGS][k])} records")
            except Exception: pass

    # ---------------------------------------------------------
    # 2. EVENTS: Deep merge
    # ---------------------------------------------------------
    combined[EVENTS] = custom_merger.merge(data_previous[EVENTS], data_current[EVENTS]) if not flags & Exclude.EVENTS else data_current[EVENTS]
    if verbose:
        try: print(f"Merging EVENTS: {len(data_previous[EVENTS])} records from left, {len(data_current[EVENTS])} recods from right, joined into {len(combined[EVENTS])} records")
        except Exception: pass

    # ---------------------------------------------------------
    # 3. GEAR: Deep merge "Changes", take "Snapshot" from current,
    #          then deduplicate consecutive identical items per SlotId
    # ---------------------------------------------------------
    combined[GEAR] = merge_gear(data_previous, data_current, verbose) if not flags & Exclude.GEAR else data_current[GEAR]

    # ---------------------------------------------------------
    # 4. INFO: Take latest
    # ---------------------------------------------------------
    combined[INFO] = data_current[INFO] 

    # ---------------------------------------------------------
    # 5. LEVELS: Deep merge, then calculate missing TimePlayedThisLevel
    # ---------------------------------------------------------
    combined[LEVELS] = merge_levels(data_previous, data_current, verbose) if not flags & Exclude.LEVELS else data_current[LEVELS]

    # ---------------------------------------------------------
    # 6. Notes: Deep merge
    # ---------------------------------------------------------
    combined[NOTES] = custom_merger.merge(data_previous[NOTES], data_current[NOTES]) if not flags & Exclude.NOTES else data_current[NOTES]
    if verbose:
        try: print(f"Merging NOTES: {len(data_previous[NOTES])} records from left, {len(data_current[NOTES])} recods from right, joined into {len(combined[NOTES])} records")
        except Exception: pass

    # ---------------------------------------------------------
    # 7. SNAPSHOTS: Deep merge
    # ---------------------------------------------------------
    combined[SNAPSHOTS] = custom_merger.merge(data_previous[SNAPSHOTS], data_current[SNAPSHOTS]) if not flags & Exclude.SNAPSHOTS else data_current[SNAPSHOTS]
    if verbose:
        try: print(f"Merging SNAPSHOTS:\n[Levels]: {len(data_previous[SNAPSHOTS]['Levels'])} records from left, {len(data_current[SNAPSHOTS]['Levels'])} recods from right, joined into {len(combined[SNAPSHOTS]['Levels'])} records")
        except Exception: pass

    # ---------------------------------------------------------
    # 8. TODOs: Deep merge
    # ---------------------------------------------------------
    combined[TODOS] = custom_merger.merge(data_previous[TODOS], data_current[TODOS]) if not flags & Exclude.TODOS else data_current[TODOS]
    if verbose:
        try: print(f"Merging TODOS: {len(data_previous[TODOS])} records from left, {len(data_current[TODOS])} recods from right, joined into {len(combined[TODOS])} records")
        except Exception: pass

    # ---------------------------------------------------------
    # 9. TALES: Deep merge
    # ---------------------------------------------------------
    combined[TALES] = custom_merger.merge(data_previous[TALES], data_current[TALES]) if not flags & Exclude.TALES else data_current[TALES]
    if verbose:
        try: print(f"Merging TALES: {len(data_previous[TALES])} records from left, {len(data_current[TALES])} recods from right, joined into {len(combined[TALES])} records")
        except Exception: pass

    # ---------------------------------------------------------
    # 10. TRAVEL: Deep merge if Version matches, sort Segments by StartTime
    # ---------------------------------------------------------
    combined[TRAVEL] = merge_travel(data_previous, data_current, verbose) if not flags & Exclude.TRAVEL else data_current[TRAVEL]

    if not dry: write_file(combined)
    else: print("Dry run, nothing saved")

    find_mismatch(combined[CATALOGS]["ItemCatalog"], "ItemCatalog")
    find_mismatch(combined[CATALOGS]["UnitCatalog"], "UnitCatalog")
    if (filename_ancestor):
        diff_key(data_ancestor[CATALOGS]["ItemCatalog"], data_previous[CATALOGS]["ItemCatalog"], data_current[CATALOGS]["ItemCatalog"], "ItemCatalog")
        diff_key(data_ancestor[CATALOGS]["UnitCatalog"], data_previous[CATALOGS]["UnitCatalog"], data_current[CATALOGS]["UnitCatalog"], "UnitCatalog")

#
# Entry point
#
def main():
    parser = argparse.ArgumentParser(description="Merge two files.")
    parser.add_argument("prev", nargs="?", help="Path to the previous file")
    parser.add_argument("curr", nargs="?", help="Path to the current file")
    parser.add_argument("-a", "--anc", nargs="?", help="Path to the common ancestor file")
    parser.add_argument("-e", "--exclude", action="extend", nargs="*", type=str, help="List of blocs to exclude from merging")
    parser.add_argument("-d", "--dry", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    if args.prev and args.curr:
        merge(args.prev, args.curr, args.anc, args.exclude, args.dry, args.verbose)
        return

    if args.prev or args.curr:
        parser.error("provide both previous and current file paths, or neither to use interactive mode")

    while True:
        filename_previous = input("Previous file path (or 'q' to quit): ").strip()
        if filename_previous.lower() == "q":
            break

        filename_current = input("Current file path (or 'q' to quit): ").strip()
        if filename_current.lower() == "q":
            break

        #filename_ancestor = input("Common ancestor file path (or 'q' to quit): ").strip()
        #if filename_ancestor.lower() == "q":
        #    break

        merge(filename_previous, filename_current)

if __name__ == "__main__":
    main()