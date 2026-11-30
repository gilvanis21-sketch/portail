-- Jeu de donnees de reference : EXACTEMENT 12 000 rendez-vous.
--
-- La seance 2 demande de faire relever ce nombre par les binomes AVANT de
-- commencer : sans lui, l'etape "verifier la restauration" n'a aucun sens.
--
-- Les dates vont du 2025-06-01 au 2026-06-30. Environ 45 % tombent apres le
-- 2026-01-01, donc le DELETE de la seance 2 en supprime une part visible sans
-- vider la table.
--
--   psql -h 10.10.12.51 -U portail -d portail -f sql/02_jeu_de_donnees.sql
--   psql -c "SELECT count(*) FROM rendez_vous;"   -- doit afficher 12000

TRUNCATE TABLE rendez_vous RESTART IDENTITY;

INSERT INTO rendez_vous (patient, site, praticien, date_rdv, heure_rdv, motif)
SELECT
    'Patient ' || lpad(i::text, 5, '0'),
    (ARRAY['Montpellier', 'Marseille', 'Toulouse', 'Perpignan'])[1 + (i % 4)],
    (ARRAY['Dr Ferrand', 'Dr Nahmani', 'Dr Oliveira',
           'Dr Bastide', 'Dr Kessler', 'Dr Lavigne'])[1 + (i % 6)],
    DATE '2025-06-01' + ((i * 7) % 395),
    (ARRAY['08:30', '09:00', '09:30', '10:00',
           '14:00', '14:30', '15:00', '15:30'])[1 + (i % 8)],
    (ARRAY['Consultation de suivi', 'Premiere consultation', 'Renouvellement',
           'Resultats d''analyses', 'Vaccination'])[1 + (i % 5)]
FROM generate_series(1, 12000) AS s(i);

ANALYZE rendez_vous;
