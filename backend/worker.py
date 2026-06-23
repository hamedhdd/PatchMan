import time
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from . import db
from . import ad_scanner
from . import wmi_scanner
from . import wmi_deployer

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("worker")

# Threading control
_worker_thread = None
_stop_event = threading.Event()
_executor = None

def run_job(job):
    """Executes a single job in a worker thread."""
    job_id = job["id"]
    job_type = job["job_type"]
    target_name = job["target_name"]
    
    logger.info(f"Starting execution of job {job_id} ({job_type} on {target_name})...")
    db.update_job_status(job_id, "Running", f"Job started by background worker.")

    try:
        if job_type == "Scan":
            # For scans, target_name is the computer name
            success, msg = wmi_scanner.scan_computer_registry(target_name, job_id)
            if success:
                # Retrieve computer settings to check for auto-update
                comp = db.get_computer_by_name(target_name)
                if comp and comp.get("auto_update") == 1:
                    # Find outdated applications
                    conn = db.get_db_connection()
                    cursor = conn.cursor()
                    cursor.execute(
                        """SELECT inst.name, sc.id as catalog_id 
                           FROM installed_software inst
                           JOIN software_catalog sc ON inst.name REGEXP sc.reg_pattern
                           WHERE inst.computer_id = ? AND inst.is_managed = 1 AND inst.status = 'Outdated'""",
                        (comp["id"],)
                    )
                    outdated_apps = cursor.fetchall()
                    conn.close()
                    
                    if outdated_apps:
                        logger.info(f"Auto-Update active for {target_name}. Queuing {len(outdated_apps)} patch installations.")
                        db.update_job_status(job_id, "Success", f"Scan successful. Auto-Update is enabled for this PC. Queuing update deployments for: " + ", ".join([row["name"] for row in outdated_apps]))
                        for row in outdated_apps:
                            # Queue an Install job in DB
                            db.create_job("Install", "Computer", f"{target_name};{row['catalog_id']}")
        
        elif job_type == "Install":
            # For installs, target_name is formatted as "computer_name;catalog_item_id"
            if ";" in target_name:
                computer_name, catalog_id_str = target_name.split(";", 1)
                try:
                    catalog_item_id = int(catalog_id_str)
                    success, msg = wmi_deployer.deploy_patch(computer_name, catalog_item_id, job_id)
                except ValueError:
                    success, msg = False, f"Invalid catalog item ID in job: {catalog_id_str}"
            else:
                success, msg = False, f"Invalid target format for install job: {target_name}. Expected format: 'computer_name;catalog_item_id'"
        
        elif job_type == "Download_Installer":
            import os
            if ";" in target_name:
                app_name, item_id_str = target_name.split(";", 1)
                try:
                    item_id = int(item_id_str)
                    local_file, msg = wmi_deployer.download_catalog_item(item_id, job_id)
                    db.update_job_status(job_id, "Success", f"Download complete! Saved as: {os.path.basename(local_file)}")
                    success, msg = True, f"Download complete: {os.path.basename(local_file)}"
                except Exception as e:
                    success, msg = False, f"Download failed: {str(e)}"
                    db.update_job_status(job_id, "Failed", msg)
            else:
                success, msg = False, f"Invalid target format for download job: {target_name}. Expected format: 'app_name;item_id'"
                db.update_job_status(job_id, "Failed", msg)

        elif job_type == "Catalog_Update":
            try:
                wmi_deployer.check_and_update_all_versions(job_id)
                success, msg = True, "Catalog update checks completed."
            except Exception as e:
                success, msg = False, f"Catalog update check failed: {str(e)}"
                db.update_job_status(job_id, "Failed", msg)

        elif job_type == "AD_Sync":
            # AD Sync job
            success, msg = ad_scanner.sync_ad()
            if success:
                db.update_job_status(job_id, "Success", msg)
            else:
                db.update_job_status(job_id, "Failed", msg)
            return

        else:
            success, msg = False, f"Unknown job type: {job_type}"

        if success:
            logger.info(f"Job {job_id} completed successfully.")
            # db.update_job_status is already called inside scan_computer_registry / deploy_patch
        else:
            logger.error(f"Job {job_id} failed: {msg}")
            # db.update_job_status is already called inside scan_computer_registry / deploy_patch
            
    except Exception as e:
        err_msg = f"Unexpected error during job execution: {str(e)}"
        logger.exception(err_msg)
        db.update_job_status(job_id, "Failed", err_msg)

def worker_loop():
    """Main worker daemon loop that polls the database for pending jobs."""
    global _executor
    logger.info("Background job worker thread started.")
    
    # Initialize thread pool
    settings = db.get_settings()
    max_workers = int(settings.get("max_concurrent_jobs", 5))
    _executor = ThreadPoolExecutor(max_workers=max_workers)
    
    # Active jobs dict (job_id -> future object)
    active_futures = {}

    while not _stop_event.is_set():
        try:
            # 1. Clean up completed futures from our active list
            completed_job_ids = []
            for job_id, future in active_futures.items():
                if future.done():
                    completed_job_ids.append(job_id)
            
            for job_id in completed_job_ids:
                del active_futures[job_id]

            # 2. Query pending jobs from database
            # We want to fill our thread pool up to max_workers
            slots_available = max_workers - len(active_futures)
            if slots_available > 0:
                conn = db.get_db_connection()
                cursor = conn.cursor()
                # Fetch pending jobs
                cursor.execute(
                    "SELECT * FROM deploy_jobs WHERE status = 'Pending' ORDER BY id ASC LIMIT ?",
                    (slots_available,)
                )
                pending_jobs = [dict(row) for row in cursor.fetchall()]
                conn.close()

                for job in pending_jobs:
                    job_id = job["id"]
                    # Submit job to execution pool
                    future = _executor.submit(run_job, job)
                    active_futures[job_id] = future
                    # Immediately mark as running in database to prevent double execution
                    db.update_job_status(job_id, "Running", "Queued in thread execution pool.")

        except Exception as e:
            logger.error(f"Error in background worker loop: {str(e)}")

        # Sleep before next poll
        time.sleep(2)

    logger.info("Shutting down thread executor pool...")
    if _executor:
        _executor.shutdown(wait=True)
    logger.info("Background job worker thread stopped.")

def start_worker():
    """Starts the background worker thread."""
    global _worker_thread, _stop_event
    if _worker_thread is not None and _worker_thread.is_alive():
        logger.warning("Worker thread is already running.")
        return

    _stop_event.clear()
    _worker_thread = threading.Thread(target=worker_loop, name="PatchManWorker")
    _worker_thread.daemon = True
    _worker_thread.start()
    logger.info("Background worker started successfully.")

def stop_worker():
    """Stops the background worker thread."""
    global _worker_thread
    if _worker_thread is None or not _worker_thread.is_alive():
        logger.warning("Worker thread is not running.")
        return

    logger.info("Stopping background worker...")
    _stop_event.set()
    _worker_thread.join(timeout=10)
    _worker_thread = None
    logger.info("Worker thread stopped.")
