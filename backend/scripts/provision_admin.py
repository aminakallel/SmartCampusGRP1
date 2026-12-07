"""Interactively create the single administrator account."""

from __future__ import annotations

import getpass
import sys
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.auth.schemas import RegisterRequest
from app.core.passwords import hash_password
from app.db.database import SessionLocal


def main() -> int:
    nom = input("Nom: ").strip()
    prenom = input("Prénom: ").strip()
    email = input("Adresse e-mail: ").strip()
    password = getpass.getpass("Mot de passe (12 caractères minimum): ")
    confirmation = getpass.getpass("Confirmer le mot de passe: ")
    if password != confirmation:
        print("Les mots de passe ne correspondent pas.", file=sys.stderr)
        return 2

    try:
        identity = RegisterRequest(
            nom=nom,
            prenom=prenom,
            email=email,
            password=password,
        )
        password_hash = hash_password(identity.password)
    except ValueError:
        print(
            "Informations invalides; vérifiez les noms, l’adresse e-mail et le mot de passe.",
            file=sys.stderr,
        )
        return 2

    try:
        with SessionLocal.begin() as session:
            admin_count = session.execute(
                text(
                    "SELECT count(*) FROM public.utilisateur "
                    "WHERE role::text = 'admin'"
                )
            ).scalar_one()
            if admin_count:
                print("Un compte administrateur existe déjà; aucun changement effectué.", file=sys.stderr)
                return 1

            session.execute(
                text(
                    """INSERT INTO public.utilisateur (
                           id, nom, prenom, email, mot_de_passe_hash, role,
                           langue_preferee, est_actif
                       ) VALUES (
                           :id, :nom, :prenom, :email, :password_hash,
                           'admin', 'fr', TRUE
                       )"""
                ),
                {
                    "id": uuid4(),
                    "nom": identity.nom,
                    "prenom": identity.prenom,
                    "email": identity.email,
                    "password_hash": password_hash,
                },
            )
    except IntegrityError:
        print(
            "Création refusée: un administrateur ou cette adresse e-mail existe déjà.",
            file=sys.stderr,
        )
        return 1
    except SQLAlchemyError:
        print("Impossible d’accéder à la base de données.", file=sys.stderr)
        return 1

    print("Compte administrateur créé. Le mot de passe n’a pas été affiché.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
