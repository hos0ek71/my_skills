"""A PostgreSQL cluster owned by this process, reachable only by a private Unix socket."""
import os
import shlex
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from psycopg.conninfo import make_conninfo


def postgres_paths():
    cloud = Path('/workspace/.toolchains/workout-pg17/usr')
    if (cloud / 'lib/postgresql/17/bin/initdb').is_file():
        return cloud / 'lib/postgresql/17/bin', cloud / 'share/postgresql/17'
    config = shutil.which('pg_config')
    if not config:
        raise RuntimeError('테스트용 PostgreSQL 서버와 pg_config가 필요합니다.')
    def setting(flag):
        return Path(subprocess.check_output([config, flag], text=True).strip())
    return setting('--bindir'), setting('--sharedir')


@contextmanager
def disposable_postgres():
    # libpq reads PGHOSTADDR and PGSERVICE even when the DSN names a Unix socket.
    # A factory imported into another process must not inherit routing or credentials.
    if any(key.startswith('PG') for key in os.environ):
        raise RuntimeError('PG* 환경 설정이 있는 프로세스입니다. python -m dev.server로 실행하세요.')
    binaries, share = postgres_paths()
    if not (binaries / 'initdb').is_file():
        raise RuntimeError('pg_config가 가리키는 디렉터리에 initdb가 없습니다.')
    with tempfile.TemporaryDirectory(prefix='wo-') as directory:
        # Both postgres and libpq parse commas as socket/host separators. Unix-domain
        # socket paths must also fit macOS's 104-byte sun_path including the terminator.
        socket_name = Path(directory) / '.s.PGSQL.5432'
        if ',' in directory or len(os.fsencode(socket_name)) >= 104:
            raise RuntimeError('TMPDIR을 쉼표가 없는 짧은 경로로 지정하세요.')
        data = Path(directory) / 'data'
        # Do not inherit third-party connection, initialization or database settings.
        env = {key: value for key, value in os.environ.items() if not key.startswith('PG')}
        subprocess.run([binaries / 'initdb', '-D', data, '-L', share, '-U', 'tester',
                        '--auth=trust', '--no-locale', '-E', 'UTF8'],
                       env=env, check=True, stdout=subprocess.DEVNULL)
        control = [binaries / 'pg_ctl', '-w', '-D', data]
        subprocess.run([*control, '-l', Path(directory) / 'postgres.log',
                        '-o', f"-k {shlex.quote(directory)} -c listen_addresses='' -p 5432", 'start'],
                       env=env, check=True, stdout=subprocess.DEVNULL)
        try:
            passfile = Path(directory) / 'empty.pgpass'
            passfile.touch(mode=0o600, exist_ok=False)
            yield make_conninfo(host=directory, port=5432, dbname='postgres', user='tester', passfile=str(passfile))
        finally:
            subprocess.run([*control, '-m', 'fast', 'stop'], env=env, check=True, stdout=subprocess.DEVNULL)
