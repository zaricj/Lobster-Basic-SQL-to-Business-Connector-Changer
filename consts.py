# consts.py
from pathlib import Path

# Main constants, please treat these carefully
MULTI_FILE_RUN: bool = False

ROOT_DIR: Path = Path(__file__).resolve().parent
DATA_DIR: Path = ROOT_DIR / "data"
LOG_DIR: Path = ROOT_DIR / "logs"

LOBSTER_URL: str = "https://nesisd02" #  IMPORTANT - Changed before runtime!
LOBSTER_SQL_REL_DIR: str = "./conf/SQL"

ENV_FILEPATH: Path = ROOT_DIR / "env" / ".env" #  IMPORTANT - Changed before runtime!
CSV_FILENAME: Path = DATA_DIR / "NESIS002.csv" #  IMPORTANT - Changed before runtime!
LOG_FILE: Path = LOG_DIR / "main.log"

STD_TIMEOUT_MS: int = 10000
POPUP_TIMEOUT_MS: int = 5000
LOGIN_READY_TIMEOUT_MS: int = 15000
LOGOUT_TIMEOUT_MS: int = 6000
WARNING_DIALOG_TIMEOUT_MS: int = 2000
TAB_SELECTED_TIMEOUT_MS: int = 6000
DIALOG_CLOSE_TIMEOUT_MS: int = 6000
POST_DIALOG_SETTLE_MS: int = 2500
DBLCLICK_RETRIES: int = 3

SKIP_PROFILES_WITH_SQL_PLACEHOLDERS: bool = True