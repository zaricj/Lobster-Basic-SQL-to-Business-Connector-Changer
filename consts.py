# consts.py
from pathlib import Path

# Main constants, please treat these carefully
MULTI_FILE_RUN: bool = False

ROOT_DIR: Path = Path(__file__).resolve().parent
DATA_DIR: Path = ROOT_DIR / "data" / "ADMIN"
LOG_DIR: Path = ROOT_DIR / "logs"

LOBSTER_URL: str = "https://nesis002"  #  IMPORTANT - Change before runtime!
LOBSTER_SQL_REL_DIR: str = "./conf/SQL"

ENV_FILEPATH: Path = ROOT_DIR / "env" / ".env"  #  IMPORTANT - Change before runtime!
CSV_FILENAME: Path = DATA_DIR / "nesis002-ADMIN-Batch1.csv"  #  IMPORTANT - Change before runtime!
LOG_FILE: Path = LOG_DIR / "main.log"

STD_TIMEOUT_MS: int = 10000
STD_HALF_TIMEOUT_MS: int = 5000
POPUP_TIMEOUT_MS: int = 5000
LOGIN_READY_TIMEOUT_MS: int = 15000
LOGOUT_TIMEOUT_MS: int = 6000
WARNING_DIALOG_TIMEOUT_MS: int = 2000
TAB_SELECTED_TIMEOUT_MS: int = 6000
DIALOG_CLOSE_TIMEOUT_MS: int = 6000
POST_DIALOG_SETTLE_MS: int = 2500
DBLCLICK_RETRIES: int = 3

SKIP_PROFILES_WITH_SQL_PLACEHOLDERS: bool = True

LATIN1_REPLACEMENTS: dict[str, str] = {
    "\u2013": "-",  # en dash –
    "\u2014": "-",  # em dash —
    "\u2018": "'",  # left single quotation mark ‘
    "\u2019": "'",  # right single quotation mark ’
    "\u201c": '"',  # left double quotation mark “
    "\u201d": '"',  # right double quotation mark ”
    "\u00a0": " ",  # non-breaking space
}

BACKUP_BEFORE_CHANGE_TEXT: str = (
    "Backup before automatic adjustment of the input agent in Phase 1. "
    "Changing input agent from 'Basic SQL' to 'Business Connector'."
)

BACKUP_AFTER_CHANGE_TEXT: str = (
    "Profile's input agent 'Basic SQL' has been successfully changed to "
    "use the 'Business Connector' input agent"
)
