# 🏋️ CUS Torino Gym Bot

Bot Telegram automatico per prenotare il tuo turno nella **Palestra Free Fitness - Sala Pesi Braccini (CUS Torino)** esattamente a **mezzanotte in punto (`00:00:00`)** non appena vengono sbloccati i posti (48 ore prima), senza dover restare svegli la notte.

---

## 📋 Prerequisiti
1. Un account su **Telegram**.
2. Essere regolarmente iscritto al **CUS Torino** con **CUS Card attiva** e **Certificato Medico validato** dalla segreteria.

---

## 🤖 FASE 1: Creare il tuo Bot su Telegram (2 minuti)

1. Apri Telegram e cerca **`@BotFather`** (l'account ufficiale con la spunta blu).
2. Avvia la chat e invia:
   ```text
   /newbot
   ```
3. Scegli un nome per il bot (es. `Marco CUS Gym`).
4. Scegli un username che finisca con `bot` (es. `MarcoCusGymBot`).
5. **Copia il Token API** che ricevi (es. `7891234567:AAFn_zWgzp...`). Ti servirà tra poco!

---

## ☁️ FASE 2: Creare il Server Gratuito su Oracle Cloud (10 minuti)

Per far funzionare il bot 24 ore su 24 anche a computer spento, usiamo **Oracle Cloud Always Free** (gratuito per sempre).

1. Iscriviti su [Oracle Cloud Free Tier](https://www.oracle.com/cloud/free/).
   *(Nota: Oracle richiede una carta di debito/credito solo per verificare l'identità, con trattenuta temporanea di ~1€ subito rimborsata. Non addebita nulla).*
2. Dalla dashboard di Oracle Cloud:
   - Apri il menu a sinistra (☰) -> **Compute** -> **Instances**.
   - Clicca su **Create Instance**.
3. Configura l'istanza:
   - **Name:** es. `custorino-bot`
   - **Image and shape** -> clicca **Edit**:
     - Image: **Canonical Ubuntu 24.04**
     - Shape: **VM.Standard.E2.1.Micro** (AMD, con etichetta *Always Free Eligible*)
   - **Add SSH keys (IMPORTANTE):**
     - Seleziona **Generate a key pair for me**.
     - Clicca **Save private key** per scaricare il file `.key` sul computer e conservalo con cura.
   - Clicca **Create**. Attendi ~1 minuto finché lo stato diventa **Running**.
4. **Assegna un IP Pubblico:**
   - Nella pagina dell'istanza, vai sulla scheda **Networking** -> clicca su **Primary VNIC** -> nel menu a sinistra clicca **IP Addresses**.
   - A destra dell'IP privato clicca sui **tre puntini (`...`)** -> **Edit**.
   - Seleziona **Ephemeral public IP** e clicca **Update**.
   - Copia il tuo **Public IPv4 Address** (es. `92.4.216.xxx`).

---

## 💻 FASE 3: Connettersi al Server dal Computer

Apri **Terminale** (Mac/Linux) o **PowerShell** (Windows) ed esegui (sostituendo percorso chiave e IP):

### Mac / Linux:
```bash
chmod 600 ~/Downloads/ssh-key-*.key
ssh -i ~/Downloads/ssh-key-*.key ubuntu@TUO_IP_PUBBLICO
```

### Windows (PowerShell):
```powershell
ssh -i "$HOME\Downloads\ssh-key-*.key" ubuntu@TUO_IP_PUBBLICO
```
*(Alla prima connessione digita `yes` e premi Invio).*

---

## 🚀 FASE 4: Scaricare e Installare il Bot sul Server

Una volta collegato al server Ubuntu, esegui questi comandi:

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/GaiaPojaghi/custorino-bot.git
cd custorino-bot
chmod +x installa.sh
./installa.sh
```
*Lo script `installa.sh` installerà automaticamente Python, Playwright/Chromium, imposterà il fuso orario di Roma (`Europe/Rome`) e configurerà il servizio `systemd` per farlo girare 24/7.*

---

## ⚙️ FASE 5: Inserire le tue credenziali

1. Apri il file `.env`:
   ```bash
   nano .env
   ```
2. Inserisci i tuoi dati:
   ```env
   TELEGRAM_BOT_TOKEN=il_token_che_ti_ha_dato_botfather
   CUS_USERNAME=tua_email@studenti.polito.it
   CUS_PASSWORD=la_tua_password_del_portale_cus
   HEADLESS=True
   ```
3. Salva ed esci: premi `Ctrl + O`, poi **Invio**, poi `Ctrl + X`.
4. Avvia il bot in background:
   ```bash
   sudo systemctl start custorino-bot
   ```
5. Verifica che sia attivo:
   ```bash
   sudo systemctl status custorino-bot
   ```
   *(Devi vedere `Active: active (running)` in verde. Premi `q` per uscire).*

---

## 📱 FASE 6: Usarlo da Telegram!

Ora puoi chiudere il terminale e spegnere il PC!

1. Apri **Telegram** e cerca il bot che hai creato con BotFather.
2. Premi **Avvia** (`/start`).
3. Usa i pulsanti:
   - **`📅 Prenota Slot Settimanale`**: fissa un giorno/ora fisso ogni settimana. Il bot si sveglia 2 notti prima alle 23:58:30 per il login e invia la prenotazione allo scatto delle **00:00:00**.
   - **`⚡ Prenota Una Volta`**: per una prenotazione singola.
   - **`📊 Stato Account & Certificato`**: controlla stato tessera e certificato medico.
   - **`📋 Mie Prenotazioni CUS`**: mostra i tuoi turni già prenotati sul portale.
   - **`🧪 Test Immediato`**: prova subito accesso e lettura slot.

A mezzanotte spaccata riceverai su Telegram la notifica con lo **screenshot della prenotazione confermata**! 🏋️
