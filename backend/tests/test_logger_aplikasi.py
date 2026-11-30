"""
tests/test_logger_aplikasi.py
Logger aplikasi `hero` tetap aktif setelah conftest menjalankan `alembic upgrade` di proses tes.
alembic/env.py memanggil fileConfig(..., disable_existing_loggers=False); tanpa itu fileConfig mematikan
logger yang sudah ada (termasuk `hero`) sehingga log aplikasi hilang di seluruh suite.
"""
import logging


def test_logger_hero_tidak_dimatikan_migrasi_alembic():
    # fixture sesi setup_test_database (conftest, autouse) sudah menjalankan alembic upgrade sebelum tes ini
    assert logging.getLogger("hero").disabled is False
