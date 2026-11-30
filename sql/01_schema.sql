-- Schema PostgreSQL du Portail de rendez-vous MediSud.
-- Reference : base.py cree exactement la meme table au demarrage (idempotent).
--
--   psql -h 10.10.12.51 -U portail -d portail -f sql/01_schema.sql

CREATE TABLE IF NOT EXISTS rendez_vous (
    id         SERIAL PRIMARY KEY,
    patient    TEXT NOT NULL,
    site       TEXT NOT NULL,
    praticien  TEXT NOT NULL,
    date_rdv   DATE NOT NULL,
    heure_rdv  TEXT NOT NULL,
    motif      TEXT,
    cree_le    TIMESTAMP NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS rendez_vous_date_idx ON rendez_vous (date_rdv);
