# =========================================================
#  TP 3 --- Le Dockerfile du Portail MediSud
#  A COMPLETER par le binome. Ce fichier est volontairement vide.
#
#  Il doit respecter les SIX REGLES vues en cours :
#    1. une image de base VERSIONNEE   (python:3.12-slim, jamais :latest)
#    2. du plus stable au plus changeant (les dependances AVANT le code)
#    3. un utilisateur NON PRIVILEGIE  (un conteneur tourne en root par defaut)
#    4. un seul processus              (pas de base dans ce conteneur)
#    5. AUCUN secret                   (il resterait dans les couches)
#    6. un .dockerignore               (sinon COPY . . emporte .git et .env)
#
#  Rappels utiles :
#    - l'application ecoute sur le port 8000 ;
#    - elle est lancee par gunicorn, sur 0.0.0.0 et NON 127.0.0.1 ;
#    - l'objet applicatif est "portail:app".
#
#  Verification : docker build -t portail:1.0 .
# =========================================================


# creer l'imagge a partir de cette versionn de pytho(3.12-slim)
FROM python:3.12-slim

# Securite : appliquer les correctifs Debian publies depuis la sortie de l'image de base
# ( libzstd1 CVE-2026-124851, signalee par trivy)
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*

# creer un utilisateurs non privilégié 
  RUN useradd --create-home --uid 10001 portail
  WORKDIR /app
  
  
# recuperer les dependances et les installer (cette couche se fait en cache)  
  COPY requirements.txt .
  RUN pip install --no-cache-dir -r requirements.txt 
  
 
# Basculer sur l'utilisateur non privilégié creer plus haut   
  USER portail
  EXPOSE 8000

  COPY --chown=portail:portail . .

# gunicorn : serveur de production, 2 workers, écoute sur toutes les interfaces
  CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "portail:app"]
  
  
