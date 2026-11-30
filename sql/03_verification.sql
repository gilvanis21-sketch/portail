-- Les trois chiffres a relever avant la seance 2, et a comparer apres
-- restauration. Le premier est LE chiffre de reference du TP.

SELECT count(*) AS total FROM rendez_vous;

SELECT count(*) AS apres_2026_01_01
FROM rendez_vous
WHERE date_rdv > DATE '2026-01-01';

SELECT site, count(*) AS rendez_vous
FROM rendez_vous
GROUP BY site
ORDER BY site;
