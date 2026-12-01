"""Test setup: a throwaway SQLite database and a test client for the API.

DATABASE_URL must be set before any project module reads it.
"""

import os
import tempfile
from pathlib import Path

import pytest

_db_dir = Path(tempfile.mkdtemp(prefix="claims_tests_"))
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{(_db_dir / 'test.db').as_posix()}"

from fastapi.testclient import TestClient
from sqlmodel import SQLModel

from api.app import app
from database.connections import engine
from database.seed import seed


async def _create_schema_and_seed() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    await seed()


@pytest.fixture(scope="session")
def client():
    # The test client runs the app on its own event loop. The setup runs on
    # that same loop through the portal, so the async engine stays valid.
    with TestClient(app) as test_client:
        test_client.portal.call(_create_schema_and_seed)
        yield test_client


def make_pdf(text: str = "Sample hospital bill") -> bytes:
    """Build a minimal valid one-page PDF containing `text`."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
        + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)
