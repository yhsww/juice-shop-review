"""Testes: commands."""
import os
import sqlite3
import tempfile
from contextlib import closing
from io import StringIO
from pathlib import Path
from unittest import mock, skipIf
from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase


class BackupCommandTests(SimpleTestCase):
    """A cópia do banco precisa ser restaurável; uma cópia ruim nunca substitui as boas."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source, self.copies = self.root / "site.sqlite3", self.root / "copias"
        self.sql(
            "create table nota(id integer primary key, texto text);"
            "insert into nota(texto) values ('primeira');"
            "create trigger nota_sem_apagar before delete on nota begin select raise(abort, 'não pode'); end;"
        )
        patched = mock.patch.dict(settings.DATABASES["default"], {"NAME": self.source})
        patched.start()
        self.addCleanup(patched.stop)

    def sql(self, script):
        with closing(sqlite3.connect(self.source)) as connection:
            connection.executescript(script)

    def backup(self, **options):
        out = StringIO()
        call_command("backup_db", dir=str(self.copies), stdout=out, **options)
        return out.getvalue()

    def files(self):
        return sorted(p.name for p in self.copies.iterdir())

    def test_copy_restores_data_and_audit_protection(self):
        self.assertIn("Cópia conferida", self.backup())
        [name] = self.files()
        with closing(sqlite3.connect(self.copies / name)) as restored:
            self.assertEqual(restored.execute("select texto from nota").fetchall(), [("primeira",)])
            with self.assertRaises(sqlite3.IntegrityError):
                restored.execute("delete from nota")

    def test_copy_is_complete_while_the_site_is_writing(self):
        with closing(sqlite3.connect(self.source)) as writer:
            writer.execute("insert into nota(texto) values ('ainda não salva')")  # transação aberta
            self.backup()
        with closing(sqlite3.connect(self.copies / self.files()[0])) as restored:
            self.assertEqual(restored.execute("select count(*) from nota").fetchone(), (1,))

    def test_keeps_only_the_newest_and_ignores_other_files(self):
        self.copies.mkdir()
        (self.copies / "anotacoes.txt").write_text("minhas")
        for _ in range(4):
            self.backup(keep=2)
        self.assertEqual(len(self.files()), 3)  # duas cópias e o arquivo alheio
        self.assertIn("anotacoes.txt", self.files())

    def test_bad_copy_is_refused_and_previous_ones_stay(self):
        self.backup()
        before = self.files()
        self.sql("drop trigger nota_sem_apagar")
        with self.assertRaisesMessage(CommandError, "gatilhos que protegem a auditoria"):
            self.backup(keep=1)
        self.source.write_bytes(b"isto nao e um banco" * 100)
        with self.assertRaises(CommandError):
            self.backup(keep=1)
        self.assertEqual(self.files(), before)

    def test_refuses_public_folder_missing_database_and_keep_zero(self):
        with self.assertRaisesMessage(CommandError, "arquivos públicos"):
            call_command("backup_db", dir=str(Path(settings.STATIC_ROOT) / "copias"))
        with self.assertRaises(CommandError):
            self.backup(keep=0)
        self.source.unlink()
        with self.assertRaisesMessage(CommandError, "não encontrado"):
            self.backup()
        self.assertFalse(self.source.exists())  # não cria um banco vazio no lugar

    @skipIf(os.name == "nt", "permissões POSIX")
    def test_copy_is_readable_only_by_the_owner(self):
        self.backup()
        self.assertEqual((self.copies / self.files()[0]).stat().st_mode & 0o777, 0o600)
