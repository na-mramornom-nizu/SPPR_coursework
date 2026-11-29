"""Start a private local PostgreSQL cluster, without modifying installed services."""

import argparse
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile

from dotenv import dotenv_values
import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parent.parent
FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def run(command, env=None, check=True):
    with tempfile.TemporaryFile() as output:
        result = subprocess.run(
            [str(part) for part in command],
            env=env,
            check=False,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=FLAGS,
        )
        output.seek(0)
        result.stdout = output.read()
    if check:
        result.check_returncode()
    return result


def prepare_database(settings, data_dir, port, parser):
    try:
        with psycopg.connect(
            host="127.0.0.1",
            port=port,
            user=settings["POSTGRES_USER"],
            password=settings["POSTGRES_PASSWORD"],
            dbname="postgres",
            autocommit=True,
            connect_timeout=5,
        ) as connection:
            running_dir = connection.execute("SHOW data_directory").fetchone()[0]
            if Path(os.path.abspath(running_dir)) != Path(os.path.abspath(data_dir)):
                parser.error(f"На порту {port} работает другой кластер PostgreSQL.")
            found = connection.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (settings["POSTGRES_DB"],)
            ).fetchone()
            if not found:
                connection.execute(
                    sql.SQL("CREATE DATABASE {}").format(sql.Identifier(settings["POSTGRES_DB"]))
                )
    except psycopg.Error:
        parser.error(
            f"Не удалось подтвердить доступ к базе проекта на порту {port}. Проверьте настройки .env."
        )
    print(f"PostgreSQL готов: 127.0.0.1:{port}; база {settings['POSTGRES_DB']}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres-bin", type=Path)
    parser.add_argument("--port", type=int, default=55432)
    parser.add_argument("--stop", action="store_true")
    args = parser.parse_args()
    executable = "pg_ctl.exe" if os.name == "nt" else "pg_ctl"
    env_path = ROOT / ".env"
    settings = dotenv_values(env_path) if env_path.exists() else {}
    bin_dir = args.postgres_bin or settings.get("PVZ_POSTGRES_BIN")
    if not bin_dir and shutil.which(executable):
        bin_dir = Path(shutil.which(executable)).parent
    if not bin_dir or not (Path(bin_dir) / executable).is_file():
        parser.error("Укажите --postgres-bin с каталогом bin установленного PostgreSQL.")
    bin_dir = Path(bin_dir).resolve()
    if settings and not settings.get("PVZ_POSTGRES_DATA"):
        parser.error("В .env настроена внешняя БД. Локальный кластер не изменён.")
    if not settings:
        if args.stop:
            return
        local_base = Path(os.getenv("LOCALAPPDATA", str(Path.home() / ".local" / "share")))
        data_dir = local_base / "PVZSelectionService" / "postgres"
        if (data_dir / "PG_VERSION").exists():
            parser.error(
                "Кластер уже существует, но .env отсутствует. Восстановите .env с паролем."
            )
        settings = {
            "DJANGO_DEBUG": "True",
            "DJANGO_SECRET_KEY": secrets.token_urlsafe(48),
            "DJANGO_ALLOWED_HOSTS": "localhost,127.0.0.1",
            "POSTGRES_DB": "pvz",
            "POSTGRES_USER": "pvz",
            "POSTGRES_PASSWORD": secrets.token_urlsafe(32),
            "POSTGRES_HOST": "127.0.0.1",
            "POSTGRES_PORT": str(args.port),
            "DJANGO_SECURE_COOKIES": "False",
            "PVZ_POSTGRES_DATA": data_dir.as_posix(),
            "PVZ_POSTGRES_BIN": bin_dir.as_posix(),
        }
        env_path.write_text(
            "\n".join(f'{key}="{value}"' for key, value in settings.items()) + "\n",
            encoding="utf-8",
        )
    data_dir = Path(settings["PVZ_POSTGRES_DATA"])
    pg_ctl = bin_dir / executable
    if args.stop:
        if (data_dir / "PG_VERSION").exists():
            status = run([pg_ctl, "-D", data_dir, "status"], check=False)
            if status.returncode == 3:
                print("База уже остановлена.")
                return
            status.check_returncode()
            run([pg_ctl, "-D", data_dir, "-m", "fast", "-w", "stop"])
            print("Локальная база остановлена.")
        return
    port = int(settings["POSTGRES_PORT"])
    with socket.socket() as probe:
        port_in_use = probe.connect_ex(("127.0.0.1", port)) == 0
    if port_in_use:
        prepare_database(settings, data_dir, port, parser)
        return

    suffix = ".exe" if os.name == "nt" else ""
    if not (data_dir / "PG_VERSION").exists():
        data_dir.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False) as password_file:
            password_file.write(settings["POSTGRES_PASSWORD"])
            password_path = Path(password_file.name)
        try:
            result = run(
                [
                    bin_dir / f"initdb{suffix}",
                    "-D",
                    data_dir,
                    "-U",
                    settings["POSTGRES_USER"],
                    "--auth=scram-sha-256",
                    "--encoding=UTF8",
                    "--locale=C",
                    f"--pwfile={password_path}",
                ],
                check=False,
            )
            if result.returncode:
                raise RuntimeError(result.stdout.decode("utf-8", errors="replace"))
        finally:
            password_path.unlink(missing_ok=True)
    status = run([pg_ctl, "-D", data_dir, "status"], check=False)
    if status.returncode:
        result = run(
            [
                pg_ctl,
                "-D",
                data_dir,
                "-l",
                data_dir.parent / "postgres.log",
                "-o",
                f"-p {port} -h 127.0.0.1",
                "-w",
                "start",
            ],
            check=False,
        )
        if result.returncode:
            raise RuntimeError(result.stdout.decode("utf-8", errors="replace"))
    prepare_database(settings, data_dir, port, parser)


if __name__ == "__main__":
    main()
