#!/bin/bash
set -e

echo "=================================================="
echo "🏋️ Installatore Automatico CUS Torino Gym Bot"
echo "=================================================="

# 1. Configura fuso orario su Roma
echo "⏰ [1/5] Impostazione fuso orario su Europe/Rome..."
sudo timedatectl set-timezone Europe/Rome

# 2. Aggiorna sistema e installa dipendenze base
echo "📦 [2/5] Aggiornamento pacchetti di sistema..."
sudo apt-get update -y
sudo apt-get install -y python3 python3-venv python3-pip curl

# 3. Crea virtualenv e installa librerie
echo "🐍 [3/5] Creazione ambiente virtuale Python e download browser..."
if [ ! -d "venv" ]; then
    python3 -m venv venv
fi
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
playwright install chromium --with-deps

# 4. Prepara file .env se non esiste
if [ ! -f ".env" ]; then
    echo "⚙️ [4/5] Creazione file di configurazione .env..."
    cp .env.example .env
fi

# 5. Configura servizio di sistema systemd per esecuzione continua 24/7
echo "🚀 [5/5] Registrazione servizio 24/7 (systemd)..."
CURRENT_USER=$(whoami)
CURRENT_DIR=$(pwd)

sudo tee /etc/systemd/system/custorino-bot.service > /dev/null <<EOF
[Unit]
Description=CUS Torino Gym Booking Telegram Bot
After=network.target

[Service]
Type=simple
User=$CURRENT_USER
WorkingDirectory=$CURRENT_DIR
ExecStart=$CURRENT_DIR/venv/bin/python3 $CURRENT_DIR/bot.py
Restart=always
RestartSec=10
EnvironmentFile=$CURRENT_DIR/.env

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable custorino-bot.service

echo ""
echo "=================================================="
echo "✅ Installazione completata con successo!"
echo "=================================================="
echo "COSA FARE ADESSO:"
echo "1. Apri e modifica il file delle tue credenziali:"
echo "   nano .env"
echo "   (Inserisci il tuo TELEGRAM_BOT_TOKEN e le tue credenziali CUS Torino)"
echo "   (Premi Ctrl+O e Invio per salvare, poi Ctrl+X per uscire)"
echo ""
echo "2. Avvia il bot con:"
echo "   sudo systemctl start custorino-bot"
echo ""
echo "3. Controlla che sia attivo con:"
echo "   sudo systemctl status custorino-bot"
echo "=================================================="
