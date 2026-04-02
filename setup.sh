#!/bin/bash
set -e

echo "============================================"
echo "  Polymarket Endgame Sweep Bot — Setup"
echo "============================================"

# Install Python 3.11 if not available
if ! command -v python3.11 &> /dev/null; then
    echo "[*] Installing Python 3.11..."
    sudo apt-get update -qq
    sudo apt-get install -y software-properties-common
    sudo add-apt-repository -y ppa:deadsnakes/ppa
    sudo apt-get update -qq
    sudo apt-get install -y python3.11 python3.11-venv python3.11-dev
    PYTHON=python3.11
else
    echo "[+] Python 3.11 found"
    PYTHON=python3.11
fi

# Fallback to python3 if 3.11 is not available
if ! command -v $PYTHON &> /dev/null; then
    PYTHON=python3
fi

echo "[*] Creating virtual environment..."
$PYTHON -m venv venv

echo "[*] Activating venv and installing dependencies..."
source venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt -q

echo "[*] Setting up .env..."
if [ ! -f .env ]; then
    cp .env.example .env
    chmod 600 .env
    echo "[+] .env created from template — edit it with your credentials"
else
    echo "[+] .env already exists — skipping"
fi

echo ""
echo "============================================"
echo "  Setup complete!"
echo "============================================"
echo ""
echo "Next steps:"
echo "  1. Edit .env with your API credentials"
echo "  2. source venv/bin/activate"
echo "  3. python main.py          (starts in DRY_RUN mode)"
echo "  4. Open http://localhost:8080 for the dashboard"
echo ""
