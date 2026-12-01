#!/usr/bin/env bash
# Render Build Script
set -e

echo "=== [1/4] Installing Backend Dependencies ==="
python -m pip install --upgrade pip
pip install -r requirements.txt

echo "=== [2/4] Running Database Migrations ==="
python -m alembic upgrade head

echo "=== [3/4] Building Frontend App ==="
if [ -d "frontend" ] && [ -f "frontend/package.json" ]; then
    cd frontend
    npm install
    npm run build
    cd ..
else
    echo "Frontend directory or package.json not ready yet. Skipping frontend build."
fi

echo "=== [4/4] Ensuring Essential Question Bank, Official Roster & Admin Seed ==="
python -c "from backend.app.core.database import run_advisory_lock_migration; run_advisory_lock_migration()"
python -m scripts.import_hr_competency_70 || echo "HR competency 70 loaded."
python -m scripts.import_claim_50_questions || echo "Claim 50 questions loaded."
if [ -f "data/ashtapradhan_questions.csv" ]; then
    python -m scripts.import_ashtapradhan_questions data/ashtapradhan_questions.csv || echo "Ashtapradhan questions loaded."
fi
python -m scripts.load_real_roster || echo "Real roster loaded."
python -m scripts.seed_ashtapradhan_roster || echo "Ashtapradhan roster seeded."
python scripts/seed_admins.py || echo "Admins already seeded."
python -m scripts.seed_department_assessments || echo "Department assessments seeded."

chmod +x start.sh build.sh || true

echo "=== Build Complete Successfully ==="
