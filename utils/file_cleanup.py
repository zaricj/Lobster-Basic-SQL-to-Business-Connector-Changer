from pathlib import Path

directory = Path(r"\\nesis002\d$\hub\conf\SQL")

files = [
    "G_V3_LFSV5_BuH_P_WE_Print_Entladeliste_(sm).properties",
    "G_V3_LFSV5_BuH_WA_Lieferschein_print_HahnKolb_(mi).properties",
    "G_V3_LFSV5_Fresenius_GOFFMC_W_WAR_STAT_NACHSENDEN_checkdir_(an).properties",
    "G_V3_LFSV5_Grundig_P_WA_Label2_Print_step2_(mi).properties",
    "G_V3_LFSV5_Grundig_P_WA_Label_Print_step2_(mi).properties",
    "G_V3_LFSV5_Grundig_P_WA_Lieferschein_step2_(mi).properties",
    "G_V3_LFSV5_Grundig_WA_Print_PackLabel_(swk).properties",
    "G_V3_LFSV5_Rewe_W_WER_PMATZUG_Confirm_(aa).properties",
    "G_V3_LFSV5_Rewe_W_WER_WEPOGR_Confirm_(aa).properties",
    "G_V4_LFSV5_Fresenius_GOFFMC_R_zaehle_WPLO_monthly_(sm).properties",
    "G_V4_LFSV8_GOHKNP_W_Automatische_Menge_Kuerzen_Update_(ah).properties",
    "G_V4_LFSV8_GOHKNP_W_Nachraeumer_umpriorisieren_(an).properties",
    "G_V4_LFSV8_Siemens_ERLSMC_WA_Print_LADELISTE_(swk).properties",
    "G_V4_LFSV8_WULINT_W_SET_APN_GXANFTXT_PSAVEAK_(ua).properties",
    "G_V4_Navision_IT-Einkauf_Lieferantenbewertung_(an).properties",
]

DRY_RUN = True  # Set to False to actually delete files

deleted = 0
not_found = 0
failed = 0

for filename in files:
    filepath = directory / filename

    try:
        if not filepath.is_file():
            print(f"[NOT FOUND] {filename}")
            not_found += 1
            continue

        if DRY_RUN:
            print(f"[DRY RUN]   Would delete: {filename}")
        else:
            filepath.unlink()
            print(f"[DELETED]   {filename}")

        deleted += 1

    except OSError as e:
        print(f"[ERROR]     {filename}: {e}")
        failed += 1

print("\n--- Summary ---")
print(f"Mode:      {'DRY RUN' if DRY_RUN else 'LIVE'}")
print(f"{'Would delete' if DRY_RUN else 'Deleted'}: {deleted}")
print(f"Not found: {not_found}")
print(f"Failed:    {failed}")