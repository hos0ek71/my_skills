import os
from pathlib import Path
from .service import Service,LocalRepo,DriveRepo,ROOT
from .demo import create
DATA=Path(os.getenv('WORKOUT_DATA_DIR',str(ROOT/'data'))); DATA.mkdir(parents=True,exist_ok=True)
def build_service():
    if os.getenv('WORKOUT_MODE')=='drive': repo=DriveRepo()
    else:
        path=DATA/'demo.xlsm'; create(path); repo=LocalRepo(path)
    return Service(repo,DATA/'drafts.sqlite3')
