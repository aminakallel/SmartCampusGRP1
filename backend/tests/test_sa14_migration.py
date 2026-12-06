"""Tests statiques de cohérence pour la migration SA-14 (0006_sa14_gestion.sql)."""

from pathlib import Path

MIGRATION_PATH = Path(__file__).resolve().parents[1] / "migrations" / "0006_sa14_gestion.sql"


def test_sa14_migration_exists_and_is_transactional() -> None:
    sql = MIGRATION_PATH.read_text(encoding="utf-8")
    assert "BEGIN;" in sql
    assert "COMMIT;" in sql
    assert "to_regtype('public.statut_dossier')" in sql
    assert "to_regtype('public.statut_qcm')" in sql
    assert "to_regtype('public.modalite_rdv')" in sql
    assert "to_regtype('public.statut_rdv')" in sql


def test_sa14_migration_aligns_foreign_keys_with_sa12_and_sa17() -> None:
    sql = MIGRATION_PATH.read_text(encoding="utf-8")
    assert "REFERENCES public.utilisateur (id)" in sql
    assert "REFERENCES public.formations_parcours (id)" in sql
    assert "parcours_id INTEGER NOT NULL" in sql
    assert "parcours_cible_id INTEGER NOT NULL" in sql
    assert "EXECUTE FUNCTION public.mettre_a_jour_modifie_le()" in sql


def test_sa14_migration_enforces_audit_invariants_and_admin_indexes() -> None:
    sql = MIGRATION_PATH.read_text(encoding="utf-8")
    assert "ck_dossier_decision_admin" in sql
    assert "derniere_question_idx <= nb_total_questions" in sql
    assert "ck_qcm_statut_termine" in sql
    assert "ck_rdv_validation_admin" in sql
    assert "ck_rdv_indisponible_motif" in sql
    assert "ck_rdv_confirme_lieu" in sql
    assert "ix_dossier_decision_admin" in sql
    assert "ix_rdv_admin" in sql
