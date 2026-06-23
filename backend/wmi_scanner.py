import winreg
import logging
from . import db

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("wmi_scanner")

UNINSTALL_KEY_64 = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
UNINSTALL_KEY_32 = r"SOFTWARE\Wow6432Node\Microsoft\Windows\CurrentVersion\Uninstall"

def scan_computer_registry(computer_name, job_id=None):
    """
    Connects to the remote registry of a computer and reads installed software.
    Updates the local database with the results.
    """
    status_msg = f"Starting Remote Registry scan for {computer_name}..."
    logger.info(status_msg)
    if job_id:
        db.update_job_status(job_id, "Running", status_msg)

    software_list = []
    
    # Target path can be double backslashed, e.g. \\COMPUTERNAME
    remote_host = f"\\\\{computer_name}"
    
    try:
        # 1. Connect to HKEY_LOCAL_MACHINE hive on remote machine
        hklm = winreg.ConnectRegistry(remote_host, winreg.HKEY_LOCAL_MACHINE)
    except OSError as e:
        err_msg = f"Failed to connect to Remote Registry on {computer_name}. Verify that the Remote Registry service is running, ports (TCP 445/RPC) are open, and credentials are correct. Error: {str(e)}"
        logger.error(err_msg)
        if job_id:
            db.update_job_status(job_id, "Failed", err_msg)
        
        # Update computer status to Offline
        comp = db.get_computer_by_name(computer_name)
        if comp:
            # We preserve status but show it couldn't connect
            # In db.py, we can add a way to update status
            conn = db.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("UPDATE computers SET status = 'Offline' WHERE name = ?", (computer_name,))
            conn.commit()
            conn.close()
        return False, err_msg

    # Define registry hives to read
    hives = [
        ("64-bit", UNINSTALL_KEY_64),
        ("32-bit", UNINSTALL_KEY_32)
    ]
    
    for hive_name, subkey_path in hives:
        logger.info(f"Scanning {hive_name} registry uninstall key on {computer_name}...")
        try:
            key = winreg.OpenKey(hklm, subkey_path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
        except OSError:
            # Subkey doesn't exist (e.g. Wow6432Node on a 32-bit OS)
            logger.info(f"{hive_name} registry key '{subkey_path}' not found or inaccessible.")
            continue

        try:
            # Enumerate subkeys under Uninstall key
            info = winreg.QueryInfoKey(key)
            subkey_count = info[0]
            
            for i in range(subkey_count):
                try:
                    subkey_name = winreg.EnumKey(key, i)
                    sub_key_path = f"{subkey_path}\\{subkey_name}"
                    sub_key = winreg.OpenKey(hklm, sub_key_path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
                    
                    app_name = None
                    app_version = None
                    app_pub = None
                    app_date = None
                    
                    # Read values
                    try:
                        app_name, _ = winreg.QueryValueEx(sub_key, "DisplayName")
                    except OSError:
                        pass
                    
                    try:
                        app_version, _ = winreg.QueryValueEx(sub_key, "DisplayVersion")
                    except OSError:
                        pass
                    
                    try:
                        app_pub, _ = winreg.QueryValueEx(sub_key, "Publisher")
                    except OSError:
                        pass
                    
                    try:
                        app_date, _ = winreg.QueryValueEx(sub_key, "InstallDate")
                    except OSError:
                        pass
                    
                    winreg.CloseKey(sub_key)
                    
                    # If we got a display name and version, record it
                    if app_name and app_version:
                        # Normalize string names to prevent SQLite errors
                        software_list.append({
                            "name": str(app_name).strip(),
                            "version": str(app_version).strip(),
                            "publisher": str(app_pub).strip() if app_pub else "",
                            "install_date": str(app_date).strip() if app_date else ""
                        })
                except OSError:
                    # Individual subkey read failure, skip
                    continue
        finally:
            winreg.CloseKey(key)

    winreg.CloseKey(hklm)

    # 2. Save software list in SQLite
    comp = db.get_computer_by_name(computer_name)
    if not comp:
        err_msg = f"Computer {computer_name} not found in database. AD Sync first."
        logger.error(err_msg)
        if job_id:
            db.update_job_status(job_id, "Failed", err_msg)
        return False, err_msg

    try:
        db.save_installed_software(comp["id"], software_list)
        success_msg = f"Scan complete for {computer_name}. Found {len(software_list)} installed applications."
        logger.info(success_msg)
        if job_id:
            db.update_job_status(job_id, "Success", success_msg)
        return True, success_msg
    except Exception as e:
        err_msg = f"Failed to save software inventory for {computer_name} in database. Error: {str(e)}"
        logger.exception(err_msg)
        if job_id:
            db.update_job_status(job_id, "Failed", err_msg)
        return False, err_msg

if __name__ == "__main__":
    import sys
    db.init_db()
    if len(sys.argv) > 1:
        target = sys.argv[1]
        success, msg = scan_computer_registry(target)
        print(f"Scan result: Success={success}, Message={msg}")
    else:
        print("Please provide a computer name to scan. Example: python wmi_scanner.py PC-01")
