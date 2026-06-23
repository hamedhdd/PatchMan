import os
import time
import shutil
import urllib.request
import logging
import win32com.client
from . import db
from . import wmi_scanner

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("wmi_deployer")

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "installer_cache")
os.makedirs(CACHE_DIR, exist_ok=True)

def get_proxy_url():
    """Returns the configured proxy URL string, or None if proxy is disabled."""
    settings = db.get_settings()
    if settings.get("proxy_enabled", "0") != "1":
        return None
    proxy_host = settings.get("proxy_host", "").strip()
    proxy_port = settings.get("proxy_port", "").strip()
    proxy_user = settings.get("proxy_user", "").strip()
    proxy_pass = settings.get("proxy_password", "").strip()
    if not proxy_host:
        return None
    proxy_url = f"{proxy_host}:{proxy_port}" if proxy_port else proxy_host
    if proxy_user and proxy_pass:
        proxy_url = f"{proxy_user}:{proxy_pass}@{proxy_url}"
    return f"http://{proxy_url}"

def download_file(url, filename, job_id=None):
    """Downloads a file from a URL to the local cache folder.
    Tries a direct connection first. Falls back to the configured proxy on timeout or HTTP 403.
    """
    local_path = os.path.join(CACHE_DIR, filename)
    if os.path.exists(local_path):
        logger.info(f"File {filename} already exists in cache, using cached file.")
        return local_path

    msg = f"Downloading installer from {url} to server cache..."
    logger.info(msg)
    if job_id:
        db.update_job_status(job_id, "Running", msg)

    req = urllib.request.Request(
        url,
        headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
    )

    def _do_download(opener, label):
        with opener.open(req, timeout=30) as response, open(local_path, 'wb') as out_file:
            shutil.copyfileobj(response, out_file)
        logger.info(f"Downloaded {filename} successfully ({label}).")

    # --- Attempt 1: direct connection ---
    try:
        direct_opener = urllib.request.build_opener()
        _do_download(direct_opener, "direct")
        return local_path
    except urllib.error.HTTPError as e:
        if e.code == 403:
            logger.warning(f"Direct download returned HTTP 403 for {url}. Will retry via proxy if configured.")
        else:
            # Non-403 HTTP error — don't retry via proxy, just fail
            err_msg = f"Failed to download installer (HTTP {e.code}): {url}. Error: {str(e)}"
            logger.error(err_msg)
            if job_id:
                db.update_job_status(job_id, "Failed", err_msg)
            raise
    except Exception as e:
        # Covers socket.timeout, urllib.error.URLError (timeout/connection refused), etc.
        if "timed out" in str(e).lower() or "timeout" in str(e).lower():
            logger.warning(f"Direct download timed out for {url}. Will retry via proxy if configured.")
        else:
            # Unexpected error — fail immediately
            err_msg = f"Failed to download installer from {url}. Error: {str(e)}"
            logger.error(err_msg)
            if job_id:
                db.update_job_status(job_id, "Failed", err_msg)
            raise

    # --- Attempt 2: proxy fallback ---
    proxy_url = get_proxy_url()
    if not proxy_url:
        err_msg = f"Direct download failed for {url} and no proxy is configured to fall back to."
        logger.error(err_msg)
        if job_id:
            db.update_job_status(job_id, "Failed", err_msg)
        raise RuntimeError(err_msg)

    try:
        logger.info(f"Retrying download via proxy: {proxy_url}")
        if job_id:
            db.update_job_status(job_id, "Running", f"Direct download failed. Retrying via proxy...")
        proxy_handler = urllib.request.ProxyHandler({'http': proxy_url, 'https': proxy_url})
        proxy_opener = urllib.request.build_opener(proxy_handler)
        _do_download(proxy_opener, f"proxy {proxy_url}")
        return local_path
    except Exception as e:
        err_msg = f"Failed to download installer via proxy from {url}. Error: {str(e)}"
        logger.error(err_msg)
        if job_id:
            db.update_job_status(job_id, "Failed", err_msg)
        raise


def download_catalog_item(item_id, job_id=None):
    """Downloads the latest installer for a catalog item, and removes the old file if it exists."""
    conn = db.get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM software_catalog WHERE id = ?", (item_id,))
    item = cursor.fetchone()
    conn.close()
    
    if not item:
        raise ValueError(f"Catalog item ID {item_id} not found.")
        
    if item["install_type"] != "URL":
        return None, "Item does not use URL download type."
        
    url = item["installer_path"]
    latest_version = item["latest_version"]
    version_nodots = latest_version.replace(".", "")
    
    # Replace templates in installer URL
    url = url.replace("{version}", latest_version).replace("{version_nodots}", version_nodots)
    
    ext = "msi" if url.lower().endswith(".msi") or "msi" in url.lower() else "exe"
    # Create a clean safe filename
    safe_name = "".join(c for c in item['name'] if c.isalnum() or c in (' ', '_', '-')).rstrip()
    filename = f"{safe_name.lower().replace(' ', '_')}_{latest_version}.{ext}"
    
    # Download new file
    local_file = download_file(url, filename, job_id)
    
    # Check if there was an old file, and delete it if it is different
    old_file_name = item["local_file"]
    if old_file_name and old_file_name != filename:
        old_file_path = os.path.join(CACHE_DIR, old_file_name)
        if os.path.exists(old_file_path):
            try:
                os.remove(old_file_path)
                msg = f"Deleted old installer file from server cache: {old_file_name}"
                logger.info(msg)
                if job_id:
                    db.update_job_status(job_id, "Running", msg)
            except Exception as e:
                logger.warning(f"Could not delete old installer file {old_file_name}: {str(e)}")
                
    # Update local_file in DB
    db.update_catalog_local_file(item_id, filename)
    return local_file, f"Downloaded new version {item['latest_version']}."

def copy_installer_to_target(computer_name, local_file_path, job_id=None):
    """Copies the installer file to the target computer's administrative share C$."""
    filename = os.path.basename(local_file_path)
    target_dir = f"\\\\{computer_name}\\C$\\Windows\\Temp\\PatchMan"
    target_file_path = os.path.join(target_dir, filename)

    msg = f"Copying installer {filename} to {computer_name} temp folder ({target_dir})..."
    logger.info(msg)
    if job_id:
        db.update_job_status(job_id, "Running", msg)

    try:
        if not os.path.exists(target_dir):
            os.makedirs(target_dir, exist_ok=True)
        shutil.copy2(local_file_path, target_file_path)
        logger.info(f"Copied installer to target: {target_file_path}")
        return f"C:\\Windows\\Temp\\PatchMan\\{filename}"
    except Exception as e:
        err_msg = f"Failed to copy installer to {computer_name} over SMB admin share. Verify network permissions, C$ access, and SMB port status. Error: {str(e)}"
        logger.error(err_msg)
        if job_id:
            db.update_job_status(job_id, "Failed", err_msg)
        raise e

def execute_installer_wmi(computer_name, remote_path, silent_args, job_id=None):
    """Connects via WMI DCOM and spawns the installer process remotely.
    Attempts to run the installer via a temporary Scheduled Task as SYSTEM for administrative rights.
    Falls back to direct process creation if task creation is restricted.
    """
    settings = db.get_settings()
    ad_domain = settings.get("ad_domain")
    ad_user = settings.get("ad_user")
    ad_password = settings.get("ad_password")

    is_msi = remote_path.lower().endswith(".msi")
    log_file_remote = "C:\\Windows\\Temp\\PatchMan\\install.log"
    status_file_remote = "C:\\Windows\\Temp\\PatchMan\\status.txt"
    task_name = f"PatchMan_Deploy_{job_id}" if job_id else f"PatchMan_Deploy_{int(time.time())}"

    # Delete any pre-existing status file on target to avoid stale completions
    status_file_smb = f"\\\\{computer_name}\\C$\\Windows\\Temp\\PatchMan\\status.txt"
    try:
        if os.path.exists(status_file_smb):
            os.remove(status_file_smb)
    except Exception as e:
        logger.warning(f"Could not check or delete pre-existing status file on target: {str(e)}")

    if is_msi:
        # Standard MSI execution command
        install_cmd = f'msiexec.exe /i "{remote_path}" {silent_args} /log "{log_file_remote}"'
        task_tr_cmd = f'cmd.exe /c \\"msiexec.exe /i \\"{remote_path}\\" {silent_args} /log \\"{log_file_remote}\\" & call echo %%errorlevel%% > \\"{status_file_remote}\\"\\"'
    else:
        # Executable silent execution command with start /wait to block cmd.exe until completion
        install_cmd = f'cmd.exe /c start /wait "" "{remote_path}" {silent_args} > "{log_file_remote}" 2>&1'
        task_tr_cmd = f'cmd.exe /c \\"start /wait \\"\\" \\"{remote_path}\\" {silent_args} > \\"{log_file_remote}\\" 2>&1 & call echo %%errorlevel%% > \\"{status_file_remote}\\"\\"'

    try:
        # Establish WMI locator
        locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
        
        # Prepare connection parameters
        user_param = None
        pass_param = None
        if ad_user and ad_password:
            user_param = f"{ad_domain}\\{ad_user}" if "\\" not in ad_user and "@" not in ad_user else ad_user
            pass_param = ad_password
            logger.info(f"Connecting to WMI on {computer_name} as {user_param}...")
        else:
            logger.info(f"Connecting to WMI on {computer_name} using current session context...")

        # ConnectServer
        try:
            wmi_service = locator.ConnectServer(computer_name, "root\\cimv2", user_param, pass_param)
        except Exception as e:
            if "local connection" in str(e).lower() or "-2147217308" in str(e):
                logger.info("Local connection credentials restricted. Retrying WMI local connection without credentials...")
                if job_id:
                    db.update_job_status(job_id, "Running", "Local connection credentials restricted. Retrying WMI connection using current process context...")
                wmi_service = locator.ConnectServer(computer_name, "root\\cimv2")
            else:
                raise e
        
        process_class = wmi_service.Get("Win32_Process")
        task_created = False

        # Attempt to run via elevated Scheduled Task as SYSTEM
        try:
            cmd_line = f'schtasks /create /tn "{task_name}" /tr "{task_tr_cmd}" /sc once /st 00:00 /ru SYSTEM /rl HIGHEST /f'
            logger.info(f"Attempting to create elevated scheduled task: {cmd_line}")
            if job_id:
                db.update_job_status(job_id, "Running", "Creating elevated scheduled task to run installer as SYSTEM...")

            in_params = process_class.Methods_("Create").InParameters.SpawnInstance_()
            in_params.CommandLine = cmd_line
            out_params = process_class.ExecMethod_("Create", in_params)
            create_ret = out_params.ReturnValue
            create_pid = out_params.ProcessId

            if create_ret == 0:
                # Poll process list to wait for schtasks.exe to finish task creation
                start_check = time.time()
                while time.time() - start_check < 5:
                    processes = wmi_service.ExecQuery(f"SELECT * FROM Win32_Process WHERE ProcessId = {create_pid}")
                    if len(processes) == 0:
                        break
                    time.sleep(0.5)

                # Verify task file exists in System32\Tasks folder
                task_file_smb = f"\\\\{computer_name}\\C$\\Windows\\System32\\Tasks\\{task_name}"
                is_local = computer_name.lower() in ("localhost", "127.0.0.1", "::1") or computer_name.upper() == os.environ.get("COMPUTERNAME", "").upper()
                if is_local:
                    local_task_file = f"C:\\Windows\\System32\\Tasks\\{task_name}"
                    task_created = os.path.exists(local_task_file) or os.path.exists(task_file_smb)
                else:
                    task_created = os.path.exists(task_file_smb)

                if task_created:
                    logger.info(f"Elevated scheduled task '{task_name}' successfully created.")
                else:
                    logger.warning(f"Scheduled task file not found in Tasks folder. Task creation failed.")
            else:
                logger.warning(f"Failed to start scheduled task creation. WMI ReturnValue: {create_ret}")
        except Exception as e:
            logger.warning(f"Error while attempting to create scheduled task: {str(e)}")

        # If task creation succeeded, trigger the task
        if task_created:
            try:
                run_cmd = f'schtasks /run /tn "{task_name}"'
                logger.info(f"Running elevated scheduled task: {run_cmd}")
                if job_id:
                    db.update_job_status(job_id, "Running", "Triggering elevated scheduled task...")

                in_params = process_class.Methods_("Create").InParameters.SpawnInstance_()
                in_params.CommandLine = run_cmd
                out_params = process_class.ExecMethod_("Create", in_params)
                run_ret = out_params.ReturnValue
                if run_ret == 0:
                    logger.info(f"Scheduled task '{task_name}' triggered successfully.")
                    return True, None, wmi_service
                else:
                    logger.warning(f"Failed to run scheduled task. schtasks /run returned {run_ret}. Falling back to direct execution...")
            except Exception as e:
                logger.warning(f"Error running scheduled task: {str(e)}. Falling back to direct execution...")

        # Fallback to direct execution
        logger.info("Falling back to direct process execution...")
        if job_id:
            db.update_job_status(job_id, "Running", f"Executing remote command directly: {install_cmd}")

        in_params = process_class.Methods_("Create").InParameters.SpawnInstance_()
        in_params.CommandLine = install_cmd
        out_params = process_class.ExecMethod_("Create", in_params)
        return_value = out_params.ReturnValue
        process_id = out_params.ProcessId

        if return_value != 0:
            err_msg = f"Failed to start remote process directly. WMI ReturnValue: {return_value}"
            logger.error(err_msg)
            if job_id:
                db.update_job_status(job_id, "Failed", err_msg)
            return False, None, wmi_service

        logger.info(f"Remote process started directly on {computer_name} with Process ID (PID): {process_id}")
        return False, process_id, wmi_service

    except Exception as e:
        err_msg = f"WMI connection or execution error on {computer_name}. Error: {str(e)}"
        logger.exception(err_msg)
        if job_id:
            db.update_job_status(job_id, "Failed", err_msg)
        raise e

def monitor_and_verify(computer_name, wmi_service, pid, app_catalog_name, job_id=None, timeout_sec=600, is_task=False):
    """Polls WMI or monitors status file to wait for the installer to exit, reads logs, deletes remote files, and verifies registry."""
    start_time = time.time()
    status_file_smb = f"\\\\{computer_name}\\C$\\Windows\\Temp\\PatchMan\\status.txt"
    task_name = f"PatchMan_Deploy_{job_id}" if job_id else ""

    if is_task:
        logger.info(f"Monitoring elevated scheduled task on {computer_name} via status file...")
        task_running = True
        while task_running:
            if time.time() - start_time > timeout_sec:
                err_msg = f"Installation timed out after {timeout_sec} seconds."
                logger.error(err_msg)
                if job_id:
                    db.update_job_status(job_id, "Failed", err_msg)
                if task_name:
                    try:
                        wmi_service.Get("Win32_Process").Create(CommandLine=f'schtasks /delete /tn "{task_name}" /f')
                    except Exception:
                        pass
                return False, err_msg

            try:
                if os.path.exists(status_file_smb):
                    logger.info("Installation status file detected.")
                    task_running = False
                else:
                    logger.debug("Waiting for installation status file...")
                    time.sleep(5)
            except Exception as e:
                logger.warning(f"Error checking status file: {str(e)}")
                time.sleep(5)

        # Read exit code from status file
        exit_code = -1
        try:
            with open(status_file_smb, 'r') as f:
                content = f.read().strip()
                if content:
                    exit_code = int(content)
            logger.info(f"Scheduled task finished. Installer exit code: {exit_code}")
            if job_id:
                db.update_job_status(job_id, "Running", f"Installer execution finished with exit code: {exit_code}")
        except Exception as e:
            logger.warning(f"Could not read exit code from status file: {str(e)}")

        # Clean up scheduled task definition
        if task_name:
            try:
                delete_cmd = f'schtasks /delete /tn "{task_name}" /f'
                logger.info(f"Cleaning up scheduled task: {delete_cmd}")
                wmi_service.Get("Win32_Process").Create(CommandLine=delete_cmd)
            except Exception as e:
                logger.warning(f"Could not delete scheduled task '{task_name}': {str(e)}")

    else:
        logger.info(f"Monitoring process PID {pid} on {computer_name}...")
        process_running = True
        while process_running:
            if time.time() - start_time > timeout_sec:
                err_msg = f"Installation timed out after {timeout_sec} seconds."
                logger.error(err_msg)
                if job_id:
                    db.update_job_status(job_id, "Failed", err_msg)
                return False, err_msg

            try:
                # Query process list
                processes = wmi_service.ExecQuery(f"SELECT * FROM Win32_Process WHERE ProcessId = {pid}")
                if len(processes) == 0:
                    logger.info(f"Process PID {pid} has completed execution.")
                    process_running = False
                else:
                    logger.debug(f"Process PID {pid} is still running...")
                    time.sleep(5)
            except Exception as e:
                logger.warning(f"Error querying remote process PID {pid}: {str(e)}")
                time.sleep(5)

    # Allow a few seconds for system stabilization and logs writing
    time.sleep(3)

    # Read the installation logs from target
    log_content = ""
    target_log_path = f"\\\\{computer_name}\\C$\\Windows\\Temp\\PatchMan\\install.log"
    logger.info(f"Reading installation logs from {target_log_path}...")
    try:
        if os.path.exists(target_log_path):
            with open(target_log_path, 'r', encoding='utf-16-le', errors='ignore') as f:
                log_content = f.read()
            # If empty (e.g. non-unicode log from EXE redirection), read as utf-8/cp1252
            if not log_content.strip():
                with open(target_log_path, 'r', encoding='utf-8', errors='ignore') as f:
                    log_content = f.read()
            logger.info("Successfully loaded installation log file contents.")
        else:
            logger.warning("Installation log file was not found on target.")
    except Exception as e:
        logger.warning(f"Could not read installation log file from target. Error: {str(e)}")

    # Update job logs in DB
    if job_id and log_content:
        db.update_job_status(job_id, "Running", f"--- INSTALLER LOGS START ---\n{log_content}\n--- INSTALLER LOGS END ---")

    # Verify installation status via a post-install registry scan
    logger.info(f"Performing post-install verification registry scan on {computer_name}...")
    if job_id:
        db.update_job_status(job_id, "Running", "Verifying installation via registry scan...")
        
    scan_success, scan_msg = wmi_scanner.scan_computer_registry(computer_name)
    if not scan_success:
        err_msg = f"Verification scan failed: {scan_msg}"
        if job_id:
            db.update_job_status(job_id, "Failed", err_msg)
        return False, err_msg

    # Connect to db to verify if version is now marked as 'Up-to-date' for this app
    conn = db.get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """SELECT inst.status, inst.version 
           FROM installed_software inst
           JOIN computers c ON inst.computer_id = c.id
           JOIN software_catalog sc ON sc.name = ?
           WHERE c.name = ? AND inst.is_managed = 1 AND inst.name REGEXP sc.reg_pattern""",
        (app_catalog_name, computer_name)
    )
    result = cursor.fetchone()
    conn.close()

    success_install = False
    version_installed = None
    if result:
        version_installed = result["version"]
        if result["status"] == "Up-to-date":
            success_install = True

    # Clean up files on the target computer
    logger.info(f"Cleaning up temp files on {computer_name}...")
    temp_dir = f"\\\\{computer_name}\\C$\\Windows\\Temp\\PatchMan"
    try:
        if os.path.exists(temp_dir):
            if success_install:
                shutil.rmtree(temp_dir, ignore_errors=True)
                logger.info(f"Deleted directory {temp_dir} on target (installation successful).")
            else:
                # Keep logs for troubleshooting, delete other files
                for f_name in os.listdir(temp_dir):
                    if not f_name.endswith('.log'):
                        file_path = os.path.join(temp_dir, f_name)
                        if os.path.isfile(file_path):
                            try:
                                os.remove(file_path)
                            except Exception:
                                pass
                logger.info(f"Cleaned up installers but preserved logs in {temp_dir} on target.")
    except Exception as e:
        logger.warning(f"Could not perform temp files cleanup on target. Error: {str(e)}")

    if result:
        if success_install:
            success_msg = f"Installation Verified! {app_catalog_name} updated successfully to version {version_installed}."
            logger.info(success_msg)
            if job_id:
                db.update_job_status(job_id, "Success", success_msg)
            return True, success_msg
        else:
            err_msg = f"Installation finished, but registry indicates version is still outdated or incorrect (Found: {version_installed})."
            logger.error(err_msg)
            if job_id:
                db.update_job_status(job_id, "Failed", err_msg)
            return False, err_msg
    else:
        err_msg = f"Installation finished, but verification scan could not locate the software '{app_catalog_name}' in the registry."
        logger.error(err_msg)
        if job_id:
            db.update_job_status(job_id, "Failed", err_msg)
        return False, err_msg

def deploy_patch(computer_name, catalog_item_id, job_id=None):
    """Orchestrates the download, copy, execution, and verification of a software patch."""
    import pythoncom
    pythoncom.CoInitialize()
    try:
        # Retrieve catalog item
        conn = db.get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM software_catalog WHERE id = ?", (catalog_item_id,))
        catalog_item = cursor.fetchone()
        conn.close()

        if not catalog_item:
            err_msg = f"Software catalog item ID {catalog_item_id} not found."
            logger.error(err_msg)
            if job_id:
                db.update_job_status(job_id, "Failed", err_msg)
            return False, err_msg

        app_name = catalog_item["name"]
        install_type = catalog_item["install_type"]
        installer_path = catalog_item["installer_path"]
        latest_version = catalog_item["latest_version"]
        version_nodots = latest_version.replace(".", "")
        
        # Replace templates in path
        installer_path = installer_path.replace("{version}", latest_version).replace("{version_nodots}", version_nodots)
        silent_args = catalog_item["silent_args"]
        
        # 1. Download file if URL, or locate local file
        try:
            if install_type == "URL":
                # Check if we already have this version downloaded
                cached_filename = catalog_item["local_file"]
                local_file = os.path.join(CACHE_DIR, cached_filename) if cached_filename else None
                
                if not local_file or not os.path.exists(local_file):
                    # We do not have it cached. Trigger download.
                    local_file, download_msg = download_catalog_item(catalog_item_id, job_id)
                else:
                    logger.info(f"Using cached local installer: {cached_filename}")
            else: # Local installer
                settings = db.get_settings()
                installer_dir = settings.get("installer_dir")
                local_file = os.path.join(installer_dir, installer_path)
                if not os.path.exists(local_file):
                    raise FileNotFoundError(f"Local installer not found at: {local_file}")
        except Exception as e:
            return False, f"Failed to acquire installer: {str(e)}"

        # 2. Copy file to target computer
        try:
            remote_path = copy_installer_to_target(computer_name, local_file, job_id)
        except Exception as e:
            return False, f"Failed to copy installer: {str(e)}"

        # 3. Execute installation
        try:
            is_task, pid, wmi_service = execute_installer_wmi(computer_name, remote_path, silent_args, job_id)
            if not is_task and pid is None:
                return False, "Failed to start installer remotely."
        except Exception as e:
            return False, f"Remote execution failed: {str(e)}"

        # 4. Monitor and verify completion
        try:
            success, msg = monitor_and_verify(computer_name, wmi_service, pid, app_name, job_id, is_task=is_task)
            return success, msg
        except Exception as e:
            err_msg = f"Post-execution verification errored: {str(e)}"
            logger.exception(err_msg)
            if job_id:
                db.update_job_status(job_id, "Failed", err_msg)
            return False, err_msg
    finally:
        pythoncom.CoUninitialize()

def check_latest_version(item):
    """Queries the external source to check for the latest version of a catalog item."""
    winget_id = item.get("winget_id")
    if winget_id:
        import subprocess
        try:
            logger.info(f"Checking latest version of {item['name']} via winget ID {winget_id}...")
            cmd = ["winget", "show", winget_id, "--source", "winget"]
            creationflags = 0x08000000 if os.name == 'nt' else 0
            # Inject proxy env vars so winget can reach the internet if proxy is configured
            env = os.environ.copy()
            proxy_url = get_proxy_url()
            if proxy_url:
                env["HTTPS_PROXY"] = proxy_url
                env["HTTP_PROXY"] = proxy_url
                logger.info(f"Running winget show via proxy: {proxy_url}")
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=15,
                creationflags=creationflags,
                encoding='utf-8',
                errors='ignore',
                env=env
            )
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    if line.strip().startswith("Version:"):
                        latest = line.split(":", 1)[1].strip()
                        # Clean up leading 'v' if present (common in tags like v8.6.7)
                        if latest.lower().startswith('v'):
                            latest = latest[1:]
                        logger.info(f"Discovered latest winget version for {item['name']}: {latest}")
                        return latest
            logger.warning(f"winget show returned non-zero code or could not find Version field for {winget_id}")
        except Exception as e:
            logger.warning(f"Failed to check latest version via winget CLI for {item['name']}: {str(e)}")

    source_url = item.get("version_source")
    regex_pattern = item.get("version_regex")
    
    if not source_url or not regex_pattern:
        return item["latest_version"]
        
    try:
        import urllib.request
        import re
        
        logger.info(f"Checking latest version of {item['name']} from {source_url}...")
        req = urllib.request.Request(
            source_url,
            headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
        )
        with urllib.request.urlopen(req, timeout=15) as response:
            content = response.read().decode('utf-8', errors='ignore')
            
        match = re.search(regex_pattern, content)
        if match:
            latest = match.group(1).strip()
            # Clean up leading 'v' if present (common in tags like v8.6.7)
            if latest.lower().startswith('v'):
                latest = latest[1:]
            logger.info(f"Discovered latest version for {item['name']}: {latest}")
            return latest
        else:
            logger.warning(f"Regex match failed for {item['name']} version query on content: {content[:200]}")
    except Exception as e:
        logger.warning(f"Failed to check latest version for {item['name']} from {source_url}: {str(e)}")
        
    return item["latest_version"]

def check_and_update_all_versions(job_id=None):
    """
    Iterates over all catalog items, checks their latest version, 
    and updates the database if a newer version is discovered.
    """
    logger.info("Starting checks for latest third-party application versions...")
    if job_id:
        db.update_job_status(job_id, "Running", "Starting catalog update version checks...")
        
    catalog = db.get_software_catalog()
    updated_count = 0
    
    for item in catalog:
        if not item.get("version_source") and not item.get("winget_id"):
            continue
            
        current_version = item["latest_version"]
        latest_version = check_latest_version(item)
        
        if latest_version and latest_version != current_version:
            db.update_catalog_item_version(item["id"], latest_version)
            msg = f"Application '{item['name']}' updated in catalog: {current_version} -> {latest_version}"
            logger.info(msg)
            if job_id:
                db.update_job_status(job_id, "Running", msg)
            updated_count += 1
            
    summary = f"Version check complete. Updated {updated_count} applications in the catalog."
    logger.info(summary)
    if job_id:
        db.update_job_status(job_id, "Success", summary)
    return updated_count
