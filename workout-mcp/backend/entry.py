import os
from pathlib import Path
from .service import Service,LocalRepo,DriveRepo,ROOT
from .demo import create
def build_service():
    data = Path(os.getenv('WORKOUT_DATA_DIR', str(ROOT / 'data')))
    data.mkdir(parents=True, exist_ok=True)
    if os.getenv('WORKOUT_MODE')=='drive': repo=DriveRepo()
    else:
        path=data/'demo.xlsm'; create(path); repo=LocalRepo(path)
    return Service(repo,data/'drafts.sqlite3')
