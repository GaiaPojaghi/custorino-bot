import asyncio
import datetime
import os
import re
from typing import Dict, Any, Optional, Tuple
from zoneinfo import ZoneInfo
from playwright.async_api import async_playwright, Page, Browser, BrowserContext

CUS_BASE_URL = "https://servizi.custorino.it"
LOGIN_URL = f"{CUS_BASE_URL}/loginareariservata.aspx"
FREE_FITNESS_URL = f"{CUS_BASE_URL}/FreeFitness.aspx"
DOCUMENTS_URL = f"{CUS_BASE_URL}/Area_Riservata/documenti"
RESERVATIONS_URL = f"{CUS_BASE_URL}/Area_Riservata/prenotazioni"

class CusTorinoClient:
    def __init__(self, username: str, password: str, headless: bool = True):
        self.username = username
        self.password = password
        self.headless = headless

    async def get_browser_and_page(self, playwright) -> Tuple[Browser, Page]:
        browser = await playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--disable-dev-shm-usage",
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-blink-features=AutomationControlled",
            ]
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800},
            locale="it-IT",
            timezone_id="Europe/Rome"
        )
        page = await context.new_page()
        return browser, page

    async def login(self, page: Page) -> Dict[str, Any]:
        """
        Logs into CUS Torino using the FreeFitness.aspx or loginareariservata.aspx page.
        Returns a dict with status, user details, and error message if any.
        """
        try:
            await page.goto(FREE_FITNESS_URL, wait_until="networkidle", timeout=30000)
            
            # Check if login form is present
            user_input = await page.query_selector("#UC_FreeFitness_TXTUsername")
            if user_input:
                await page.fill("#UC_FreeFitness_TXTUsername", self.username)
                await page.fill("#UC_FreeFitness_TXTPassword", self.password)
                await page.click("#UC_FreeFitness_BTNLogin")
                await page.wait_for_timeout(3000)
            
            # Check for error message
            err_elem = await page.query_selector("#UC_FreeFitness_LBLCredenzialiErrate")
            if err_elem:
                err_text = (await err_elem.inner_text()).strip()
                if err_text:
                    return {"success": False, "error": f"Errore credenziali: {err_text}"}

            content = await page.content()
            
            # Verify login status
            is_logged_in = "HFLoggato\" value=\"True\"" in content or "Area riservata" in content
            if not is_logged_in:
                # Try fallback login through loginareariservata.aspx
                await page.goto(LOGIN_URL, wait_until="networkidle", timeout=30000)
                await page.fill("#UC_Login_TXTUser", self.username)
                await page.fill("#UC_Login_TXTPwd", self.password)
                await page.click("#UC_Login_BTNLogin1")
                await page.wait_for_timeout(3000)
                
                content = await page.content()
                is_logged_in = "Area riservata" in content or "Logout" in content

            if not is_logged_in:
                return {"success": False, "error": "Login fallito: credenziali non accettate o errore portale."}

            # Extract user name if visible
            user_name_match = re.search(r'class="username"[^>]*>([^<]+)<', content)
            user_name = user_name_match.group(1).strip() if user_name_match else "Utente"

            return {
                "success": True,
                "user_name": user_name,
                "url": page.url
            }
        except Exception as e:
            return {"success": False, "error": f"Eccezione durante il login: {str(e)}"}

    async def check_medical_certificate(self, page: Page) -> Dict[str, Any]:
        """
        Navigates to Area_Riservata/documenti and checks medical certificate status.
        """
        try:
            await page.goto(DOCUMENTS_URL, wait_until="networkidle", timeout=30000)
            text = await page.inner_text("body")
            
            # Search table for CERTIFICATO_MEDICO
            rows = await page.query_selector_all("table tr")
            cert_found = False
            is_validated = False
            submission_date = None
            valid_until = None

            for row in rows:
                row_text = await row.inner_text()
                if "CERTIFICATO_MEDICO" in row_text:
                    cert_found = True
                    parts = [p.strip() for p in row_text.split() if p.strip()]
                    # Typically: CERTIFICATO_MEDICO <INSERIMENTO> [VALIDATO]
                    dates = re.findall(r'\d{2}/\d{2}/\d{4}', row_text)
                    if len(dates) >= 1:
                        submission_date = dates[0]
                    if len(dates) >= 2:
                        is_validated = True
                        valid_until = dates[1]
                    break

            return {
                "cert_found": cert_found,
                "is_validated": is_validated,
                "submission_date": submission_date,
                "valid_until": valid_until,
                "raw_summary": "Validato" if is_validated else "In attesa di convalida da parte della segreteria CUS"
            }
        except Exception as e:
            return {"error": str(e), "is_validated": False}

    async def get_active_reservations(self, page: Page) -> list:
        """
        Navigates to Area_Riservata/prenotazioni and extracts current active bookings.
        """
        reservations = []
        try:
            await page.goto(RESERVATIONS_URL, wait_until="networkidle", timeout=30000)
            rows = await page.query_selector_all("table tr, .prenotazione-item")
            for row in rows:
                txt = (await row.inner_text()).strip()
                if txt and any(k in txt.lower() for k in ["braccini", "free fitness", "sala pesi"]):
                    reservations.append(txt)
        except Exception as e:
            reservations.append(f"Errore lettura prenotazioni: {e}")
        return reservations

    async def get_status_overview(self) -> Dict[str, Any]:
        """
        Connects, logs in and returns status of account and medical certificate.
        """
        async with async_playwright() as playwright:
            browser, page = await self.get_browser_and_page(playwright)
            try:
                login_res = await self.login(page)
                if not login_res["success"]:
                    return {"success": False, "error": login_res["error"]}
                cert_res = await self.check_medical_certificate(page)
                return {
                    "success": True,
                    "user_name": login_res.get("user_name", "Utente"),
                    "certificate": cert_res
                }
            except Exception as e:
                return {"success": False, "error": str(e)}
            finally:
                await browser.close()

    async def get_reservations_list(self) -> list:
        """
        Connects, logs in and returns active reservations.
        """
        async with async_playwright() as playwright:
            browser, page = await self.get_browser_and_page(playwright)
            try:
                login_res = await self.login(page)
                if not login_res["success"]:
                    return [f"Errore login: {login_res['error']}"]
                return await self.get_active_reservations(page)
            except Exception as e:
                return [f"Errore lettura: {str(e)}"]
            finally:
                await browser.close()

    async def execute_booking(
        self,
        target_date: datetime.date,
        target_time: str,
        wait_until_midnight: bool = False,
        screenshot_dir: str = "/tmp"
    ) -> Dict[str, Any]:
        """
        Attempts to book a slot for target_date at target_time in Palestra Braccini.
        If wait_until_midnight is True, keeps connection alive and triggers right at 00:00:00.
        """
        target_date_str = target_date.strftime("%d/%m/%Y")
        screenshot_path = os.path.join(
            screenshot_dir, 
            f"booking_{target_date.strftime('%Y%m%d')}_{target_time.replace(':', '').replace(' ', '')}_{int(datetime.datetime.now().timestamp())}.png"
        )
        
        async with async_playwright() as playwright:
            browser, page = await self.get_browser_and_page(playwright)
            page.on("dialog", lambda dialog: dialog.accept())
            try:
                # 1. Login
                login_res = await self.login(page)
                if not login_res["success"]:
                    await page.screenshot(path=screenshot_path)
                    return {
                        "success": False,
                        "error": login_res["error"],
                        "screenshot": screenshot_path
                    }

                # 2. Check medical certificate notice on FreeFitness
                await page.goto(FREE_FITNESS_URL, wait_until="networkidle", timeout=30000)
                page_text = await page.inner_text("body")
                
                if "inserisci un certificato medico" in page_text.lower():
                    await page.screenshot(path=screenshot_path)
                    return {
                        "success": False,
                        "error": "Impossibile prenotare: il certificato medico risulta ancora IN ATTESA DI VALIDAZIONE da parte della segreteria CUS Torino.",
                        "screenshot": screenshot_path,
                        "needs_certificate": True
                    }

                # 3. Wait until midnight if requested
                if wait_until_midnight:
                    rome_tz = ZoneInfo("Europe/Rome")
                    now_rome = datetime.datetime.now(rome_tz)
                    if now_rome.hour >= 23:
                        target_midnight = (now_rome + datetime.timedelta(days=1)).replace(
                            hour=0, minute=0, second=0, microsecond=50000
                        )
                    else:
                        target_midnight = now_rome.replace(hour=0, minute=0, second=0, microsecond=50000)
                        if target_midnight < now_rome:
                            target_midnight += datetime.timedelta(days=1)

                    wait_seconds = (target_midnight - now_rome).total_seconds()
                    if 0 < wait_seconds < 900:  # If within 15 minutes of midnight
                        print(f"Login completato. Attesa fino a mezzanotte ({target_midnight.strftime('%H:%M:%S')}): {wait_seconds:.2f}s...")
                        if wait_seconds > 3:
                            await asyncio.sleep(wait_seconds - 2)
                        # Sleep final milliseconds to hit midnight precisely
                        now_rome = datetime.datetime.now(rome_tz)
                        rem = (target_midnight - now_rome).total_seconds()
                        if rem > 0:
                            await asyncio.sleep(rem)
                    
                    # Refresh page at 00:00:00 sharp using domcontentloaded for maximum speed
                    print("Mezzanotte scattata! Ricarico la pagina per caricare i nuovi slot...")
                    await page.goto(FREE_FITNESS_URL, wait_until="domcontentloaded", timeout=20000)

                # 4. Select Target Date
                MONTHS_IT = [
                    "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
                    "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"
                ]
                day_num = str(target_date.day)
                month_it = MONTHS_IT[target_date.month - 1]
                day_selector = f"#UC_FreeFitness_Calendar1 a[title*='{day_num} {month_it}'], #UC_FreeFitness_Calendar1 a:text-is('{day_num}')"

                date_clicked = False
                max_attempts = 15 if wait_until_midnight else 3
                for attempt in range(max_attempts):
                    day_link = await page.query_selector(day_selector)
                    if day_link and await day_link.is_visible():
                        print(f"Giorno {day_num} trovato al tentativo {attempt + 1}. Clicco...")
                        await day_link.click()
                        date_clicked = True
                        break
                    
                    if attempt < max_attempts - 1:
                        print(f"Giorno {day_num} non ancora attivo (tentativo {attempt + 1}/{max_attempts}). Attendo 1s...")
                        await asyncio.sleep(1)
                        try:
                            await page.goto(FREE_FITNESS_URL, wait_until="domcontentloaded", timeout=15000)
                        except Exception:
                            pass

                if not date_clicked:
                    await page.screenshot(path=screenshot_path)
                    return {
                        "success": False,
                        "error": f"Giorno {day_num} ({target_date_str}) non cliccabile o non ancora disponibile nel calendario.",
                        "screenshot": screenshot_path,
                        "date_clicked": False,
                        "slot_clicked": False,
                        "confirmed": False
                    }

                # Wait for slots table (UC_FreeFitness_GVPeriodi)
                try:
                    await page.wait_for_selector("#UC_FreeFitness_GVPeriodi", timeout=5000)
                except Exception:
                    await page.wait_for_timeout(2000)

                # 5. Select Target Time Slot in GVPeriodi table
                match_hour = re.search(r'(\d{1,2})[:.](\d{2})', target_time)
                req_start = f"{int(match_hour.group(1)):02d}:{match_hour.group(2)}" if match_hour else target_time.strip()

                slot_rows = await page.query_selector_all("#UC_FreeFitness_GVPeriodi tr")
                slot_clicked = False
                slot_error = None

                for row in slot_rows:
                    inizio_elem = await row.query_selector("span[id*='LBLInizio']")
                    periodo_elem = await row.query_selector("span[id*='LBLPeriodo']")
                    if not inizio_elem:
                        continue

                    inizio_str = (await inizio_elem.inner_text()).strip()
                    periodo_str = (await periodo_elem.inner_text()).strip() if periodo_elem else ""

                    if inizio_str.startswith(req_start) or req_start in periodo_str:
                        posti_elem = await row.query_selector("span[id*='LBLPosti']")
                        posti_text = (await posti_elem.inner_text()).strip() if posti_elem else ""
                        print(f"Trovata riga per orario {target_time}: Inizio={inizio_str}, Periodo={periodo_str}, Posti={posti_text}")

                        if "full" in posti_text.lower():
                            slot_error = f"Lo slot delle {target_time} risulta già esaurito (Full)."
                            break

                        cb = await row.query_selector("input[type='checkbox']")
                        if cb:
                            if await cb.is_disabled():
                                slot_error = f"Lo slot delle {target_time} non è selezionabile (esaurito/disabilitato)."
                                break
                            await cb.check()
                            slot_clicked = True
                            print(f"Checkbox selezionata con successo per lo slot {target_time}.")
                            break

                if not slot_clicked:
                    await page.screenshot(path=screenshot_path)
                    return {
                        "success": False,
                        "error": slot_error or f"Impossibile selezionare lo slot orario {target_time}.",
                        "screenshot": screenshot_path,
                        "date_clicked": True,
                        "slot_clicked": False,
                        "confirmed": False
                    }

                # 6. Click Confirm button (#UC_FreeFitness_LBConferma)
                conferma_btn = await page.query_selector("#UC_FreeFitness_LBConferma, a:has-text('Conferma')")
                confirmed = False
                if conferma_btn and await conferma_btn.is_visible():
                    print("Clicco pulsante Conferma...")
                    await conferma_btn.click()
                    confirmed = True
                    await page.wait_for_timeout(3000)

                # 7. Take screenshot of result & verify
                await page.screenshot(path=screenshot_path)
                result_text = await page.inner_text("body")
                content = await page.content()
                
                success = any(k in result_text.lower() for k in [
                    "prenotazione effettuata",
                    "prenotazione inserita",
                    "prenotazione registrata",
                    "prenotazione avvenuta",
                    "confermata",
                    "eliminazione prenotazione"
                ]) or ("HFPrenotato\" value=\"True\"" in content)
                
                return {
                    "success": success,
                    "date": target_date_str,
                    "time": target_time,
                    "date_clicked": date_clicked,
                    "slot_clicked": slot_clicked,
                    "confirmed": confirmed,
                    "screenshot": screenshot_path,
                    "message": "Prenotazione effettuata con successo!" if success else "Richiesta inviata. Verifica lo screenshot allegato."
                }
            except Exception as e:
                try:
                    await page.screenshot(path=screenshot_path)
                except Exception:
                    pass
                return {
                    "success": False,
                    "error": f"Errore durante la prenotazione: {str(e)}",
                    "screenshot": screenshot_path
                }
            finally:
                await browser.close()
