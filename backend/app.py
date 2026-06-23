import os
import logging
from flask import Flask, jsonify, request, render_template, send_from_directory
from werkzeug.utils import secure_filename

from . import db
from . import worker

# Set up logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("app")

# Initialize Flask App
# We configure templates and static folder relative to this file
template_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend", "templates")
static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend", "static")

app = Flask(__name__, template_folder=template_dir, static_folder=static_dir)
app.config['SECRET_KEY'] = 'patchman-secret-key-12345'

# Auto-initialize DB and worker
db.init_db()
worker.start_worker()

# Helper: Ensure installer folder exists
def get_installer_directory():
    settings = db.get_settings()
    directory = settings.get("installer_dir")
    if not os.path.exists(directory):
        os.makedirs(directory, exist_ok=True)
    return directory

# --- Web UI Routes ---

@app.route("/")
@app.route("/dashboard")
def dashboard():
    """Renders the main frontend dashboard page."""
    return render_template("index.html")

# --- REST API Endpoints ---

@app.route("/api/dashboard-stats", methods=["GET"])
def get_dashboard_stats():
    """Returns summarized stats for the dashboard charts and counters."""
    conn = db.get_db_connection()
    cursor = conn.cursor()
    
    # Total computers
    cursor.execute("SELECT COUNT(*) FROM computers")
    total_computers = cursor.fetchone()[0]
    
    # Online/Offline status
    cursor.execute("SELECT COUNT(*) FROM computers WHERE status = 'Online'")
    online_computers = cursor.fetchone()[0]
    offline_computers = total_computers - online_computers
    
    # compliance stats
    # A computer is non-compliant if it has at least one 'Outdated' managed app
    cursor.execute("""
        SELECT COUNT(DISTINCT computer_id) 
        FROM installed_software 
        WHERE is_managed = 1 AND status = 'Outdated'
    """)
    non_compliant = cursor.fetchone()[0]
    
    # Compliant computers (have scanned, but zero outdated apps)
    cursor.execute("""
        SELECT COUNT(DISTINCT id) FROM computers 
        WHERE status = 'Online' AND id NOT IN (
            SELECT DISTINCT computer_id FROM installed_software WHERE is_managed = 1 AND status = 'Outdated'
        )
    """)
    compliant = cursor.fetchone()[0]
    
    # Never scanned computers
    cursor.execute("""
        SELECT COUNT(*) FROM computers 
        WHERE id NOT IN (SELECT DISTINCT computer_id FROM installed_software)
    """)
    never_scanned = cursor.fetchone()[0]

    # Quick summary of the most common outdated apps
    cursor.execute("""
        SELECT name, COUNT(*) as count 
        FROM installed_software 
        WHERE is_managed = 1 AND status = 'Outdated'
        GROUP BY name 
        ORDER BY count DESC 
        LIMIT 5
    """)
    common_outdated = [{"name": row["name"], "count": row["count"]} for row in cursor.fetchall()]

    conn.close()
    
    return jsonify({
        "total_computers": total_computers,
        "online": online_computers,
        "offline": offline_computers,
        "compliant": compliant,
        "non_compliant": non_compliant,
        "never_scanned": never_scanned,
        "common_outdated": common_outdated
    })

@app.route("/api/computers", methods=["GET"])
def get_computers_list():
    """Returns all domain computers, grouped with their software compliance status."""
    computers = db.get_computers()
    
    # For each computer, query installed software compliance count
    conn = db.get_db_connection()
    cursor = conn.cursor()
    
    enriched_computers = []
    for comp in computers:
        cursor.execute(
            "SELECT COUNT(*) FROM installed_software WHERE computer_id = ? AND is_managed = 1 AND status = 'Outdated'",
            (comp["id"],)
        )
        outdated_count = cursor.fetchone()[0]
        
        cursor.execute(
            "SELECT COUNT(*) FROM installed_software WHERE computer_id = ? AND is_managed = 1 AND status = 'Up-to-date'",
            (comp["id"],)
        )
        uptodate_count = cursor.fetchone()[0]
        
        comp_dict = dict(comp)
        comp_dict["outdated_apps"] = outdated_count
        comp_dict["uptodate_apps"] = uptodate_count
        
        if outdated_count > 0:
            comp_dict["compliance_status"] = "Outdated"
        elif uptodate_count > 0:
            comp_dict["compliance_status"] = "Compliant"
        else:
            comp_dict["compliance_status"] = "Never Scanned"
            
        enriched_computers.append(comp_dict)
        
    conn.close()
    return jsonify(enriched_computers)

@app.route("/api/computers/<int:computer_id>/software", methods=["GET"])
def get_computer_software(computer_id):
    """Returns the list of all installed software on a target computer."""
    software = db.get_installed_software(computer_id)
    return jsonify(software)

@app.route("/api/catalog", methods=["GET", "POST"])
def manage_catalog():
    """Manages CRUD for the central managed application catalog."""
    if request.method == "GET":
        catalog = db.get_software_catalog()
        return jsonify(catalog)
        
    elif request.method == "POST":
        data = request.json
        try:
            db.add_catalog_item(
                name=data["name"],
                reg_pattern=data["reg_pattern"],
                latest_version=data["latest_version"],
                install_type=data["install_type"],
                installer_path=data["installer_path"],
                silent_args=data["silent_args"],
                winget_id=data.get("winget_id")
            )
            return jsonify({"success": True, "message": f"Added {data['name']} to catalog."})
        except Exception as e:
            return jsonify({"success": False, "message": str(e)}), 400

@app.route("/api/catalog/<int:item_id>", methods=["PUT", "DELETE"])
def update_catalog(item_id):
    """Updates or deletes a specific managed software catalog entry."""
    if request.method == "PUT":
        data = request.json
        try:
            db.update_catalog_item(
                item_id=item_id,
                name=data["name"],
                reg_pattern=data["reg_pattern"],
                latest_version=data["latest_version"],
                install_type=data["install_type"],
                installer_path=data["installer_path"],
                silent_args=data["silent_args"],
                winget_id=data.get("winget_id")
            )
            return jsonify({"success": True, "message": "Updated catalog item successfully."})
        except Exception as e:
            return jsonify({"success": False, "message": str(e)}), 400
            
    elif request.method == "DELETE":
        try:
            db.delete_catalog_item(item_id)
            return jsonify({"success": True, "message": "Deleted catalog item."})
        except Exception as e:
            return jsonify({"success": False, "message": str(e)}), 400

@app.route("/api/settings", methods=["GET", "POST"])
def manage_settings():
    """Manages active directory and system configuration settings."""
    if request.method == "GET":
        settings = db.get_settings()
        # Hide passwords for security
        settings_exposed = settings.copy()
        if settings_exposed.get("ad_password"):
            settings_exposed["ad_password"] = "********"
        if settings_exposed.get("proxy_password"):
            settings_exposed["proxy_password"] = "********"
        return jsonify(settings_exposed)
        
    elif request.method == "POST":
        data = request.json
        # Handle password overwrite guards
        if data.get("ad_password") == "********":
            existing = db.get_settings()
            data["ad_password"] = existing.get("ad_password", "")
        if data.get("proxy_password") == "********":
            existing = db.get_settings()
            data["proxy_password"] = existing.get("proxy_password", "")
            
        try:
            db.update_settings(data)
            return jsonify({"success": True, "message": "Settings updated successfully."})
        except Exception as e:
            return jsonify({"success": False, "message": str(e)}), 400

@app.route("/api/upload-installer", methods=["POST"])
def upload_installer():
    """Handles HTTP POST file uploads for hosting local MSI/EXE installers on this server."""
    if 'file' not in request.files:
        return jsonify({"success": False, "message": "No file part in the request."}), 400
        
    file = request.files['file']
    if file.filename == '':
        return jsonify({"success": False, "message": "No file selected."}), 400
        
    if file:
        filename = secure_filename(file.filename)
        save_dir = get_installer_directory()
        save_path = os.path.join(save_dir, filename)
        
        try:
            file.save(save_path)
            logger.info(f"File uploaded and saved to: {save_path}")
            return jsonify({
                "success": True, 
                "message": f"File {filename} uploaded successfully.",
                "filename": filename
            })
        except Exception as e:
            return jsonify({"success": False, "message": str(e)}), 500

@app.route("/api/computers/<int:computer_id>/settings", methods=["POST"])
def update_computer_settings(computer_id):
    """Updates individual settings for a computer (like toggling auto-update)."""
    data = request.json
    auto_update = data.get("auto_update")
    
    if auto_update is None:
        return jsonify({"success": False, "message": "Missing auto_update field."}), 400
        
    try:
        db.update_computer_settings(computer_id, int(auto_update))
        return jsonify({"success": True, "message": "Computer settings updated successfully."})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

@app.route("/api/catalog/<int:item_id>/download", methods=["POST"])
def download_catalog_installer(item_id):
    """Triggers an on-demand download of the latest installer file for this catalog item."""
    try:
        # Fetch catalog item name
        conn = db.get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM software_catalog WHERE id = ?", (item_id,))
        row = cursor.fetchone()
        conn.close()
        
        if not row:
            return jsonify({"success": False, "message": "Catalog item not found."}), 404
            
        app_name = row["name"]
        
        # Create a Job in DB (delegated to worker via composite target name)
        composite_target = f"{app_name};{item_id}"
        job_id = db.create_job("Download_Installer", "Server", composite_target)
        
        return jsonify({"success": True, "message": f"Download job for {app_name} queued.", "job_id": job_id})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

@app.route("/api/catalog/check-updates", methods=["POST"])
def check_catalog_updates():
    """Triggers an on-demand check for the latest versions of all applications in the catalog."""
    try:
        job_id = db.create_job("Catalog_Update", "Catalog", "All Applications")
        return jsonify({"success": True, "message": "Catalog version check job queued.", "job_id": job_id})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

@app.route("/api/jobs", methods=["GET"])
def get_jobs_list():
    """Returns the audit log listing of execution jobs."""
    limit = request.args.get("limit", 50, type=int)
    jobs = db.get_jobs(limit)
    return jsonify(jobs)

@app.route("/api/jobs/<int:job_id>", methods=["GET"])
def get_job_details(job_id):
    """Returns status and live progress console output for a single job."""
    job = db.get_job_by_id(job_id)
    if job:
        return jsonify(job)
    return jsonify({"error": "Job not found"}), 404

@app.route("/api/ad-sync", methods=["POST"])
def trigger_ad_sync():
    """Queues a job to query LDAP and sync Active Directory computers."""
    try:
        job_id = db.create_job("AD_Sync", "Domain", "Active Directory")
        return jsonify({"success": True, "message": "AD Sync queued.", "job_id": job_id})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

@app.route("/api/scan", methods=["POST"])
def trigger_scan():
    """Queues a scan job for a specific computer, an OU container, or all endpoints."""
    data = request.json
    target_type = data.get("target_type")   # 'Computer', 'OU', or 'All'
    target_name = data.get("target_name")   # Computer name, OU distinguishedName, or empty for 'All'
    
    if not target_type or not target_name:
        return jsonify({"success": False, "message": "Missing target_type or target_name."}), 400

    try:
        if target_type == "Computer":
            job_id = db.create_job("Scan", "Computer", target_name)
            return jsonify({"success": True, "message": f"Scan job queued for {target_name}.", "job_ids": [job_id]})
            
        elif target_type == "OU":
            # Find all computers belonging to this OU
            conn = db.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT name FROM computers WHERE ou = ?", (target_name,))
            computers = [row["name"] for row in cursor.fetchall()]
            conn.close()
            
            if not computers:
                return jsonify({"success": False, "message": f"No computers found in OU: {target_name}"}), 400
                
            job_ids = []
            for comp in computers:
                job_ids.append(db.create_job("Scan", "Computer", comp))
            return jsonify({"success": True, "message": f"Queued {len(job_ids)} scan jobs for OU: {target_name}.", "job_ids": job_ids})
            
        elif target_type == "All":
            computers = db.get_computers()
            if not computers:
                return jsonify({"success": False, "message": "No computers found in database to scan."}), 400
                
            job_ids = []
            for comp in computers:
                job_ids.append(db.create_job("Scan", "Computer", comp["name"]))
            return jsonify({"success": True, "message": f"Queued {len(job_ids)} scan jobs for all computers.", "job_ids": job_ids})
            
        else:
            return jsonify({"success": False, "message": "Invalid target_type."}), 400
            
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

@app.route("/api/deploy", methods=["POST"])
def trigger_deploy():
    """Queues an installation job to deploy a third-party application patch."""
    data = request.json
    computer_name = data.get("computer_name")
    catalog_item_id = data.get("catalog_item_id")
    
    if not computer_name or not catalog_item_id:
        return jsonify({"success": False, "message": "Missing computer_name or catalog_item_id."}), 400

    try:
        # Formulate composite target_name so worker can parse computer and patch ID
        composite_target = f"{computer_name};{catalog_item_id}"
        
        # Verify app exists in catalog
        conn = db.get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM software_catalog WHERE id = ?", (catalog_item_id,))
        cat_row = cursor.fetchone()
        conn.close()
        
        if not cat_row:
            return jsonify({"success": False, "message": f"Catalog item ID {catalog_item_id} not found."}), 400
            
        app_name = cat_row["name"]
        job_id = db.create_job("Install", "Computer", composite_target)
        
        # Add details to log init
        db.update_job_status(job_id, "Pending", f"Deployment job created: Install {app_name} on {computer_name}.")
        
        return jsonify({
            "success": True, 
            "message": f"Deployment job queued for {app_name} on {computer_name}.", 
            "job_id": job_id
        })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

# --- WinGet Integration Helpers and Endpoints ---

def build_proxy_opener(settings=None):
    """Builds a urllib opener with proxy configured from settings, or default if disabled."""
    import urllib.request
    if settings is None:
        settings = db.get_settings()
    if settings.get("proxy_enabled", "0") != "1":
        return urllib.request.build_opener()  # No proxy
    proxy_host = settings.get("proxy_host", "").strip()
    proxy_port = settings.get("proxy_port", "").strip()
    proxy_user = settings.get("proxy_user", "").strip()
    proxy_pass = settings.get("proxy_password", "").strip()
    if not proxy_host:
        return urllib.request.build_opener()
    proxy_url = f"{proxy_host}:{proxy_port}" if proxy_port else proxy_host
    if proxy_user and proxy_pass:
        proxy_url = f"{proxy_user}:{proxy_pass}@{proxy_url}"
    proxy_url = f"http://{proxy_url}"
    proxy_handler = urllib.request.ProxyHandler({'http': proxy_url, 'https': proxy_url})
    return urllib.request.build_opener(proxy_handler)

def fetch_winget_manifest(package_id, version):
    import urllib.request
    import urllib.error
    
    settings = db.get_settings()
    opener = build_proxy_opener(settings)
    
    first_letter = package_id[0].lower()
    folder_path = package_id.replace('.', '/')
    
    # Try installer.yaml first
    installer_url = f"https://raw.githubusercontent.com/microsoft/winget-pkgs/master/manifests/{first_letter}/{folder_path}/{version}/{package_id}.installer.yaml"
    yaml_content = None
    
    req = urllib.request.Request(installer_url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
    try:
        with opener.open(req, timeout=10) as response:
            yaml_content = response.read().decode('utf-8', errors='ignore')
    except urllib.error.HTTPError as e:
        if e.code == 404:
            # Fallback to single-file .yaml manifest
            single_url = f"https://raw.githubusercontent.com/microsoft/winget-pkgs/master/manifests/{first_letter}/{folder_path}/{version}/{package_id}.yaml"
            logger.info(f"installer.yaml not found. Trying fallback: {single_url}")
            req_single = urllib.request.Request(single_url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
            try:
                with opener.open(req_single, timeout=10) as response:
                    yaml_content = response.read().decode('utf-8', errors='ignore')
            except Exception as ex:
                logger.error(f"Fallback manifest search failed: {str(ex)}")
                raise ex
        else:
            logger.error(f"HTTP error fetching installer.yaml: {str(e)}")
            raise e
            
    if not yaml_content:
        raise FileNotFoundError(f"Could not retrieve manifest for {package_id} version {version}")
        
    return yaml_content

def parse_manifest_installers(yaml_content):
    lines = yaml_content.splitlines()
    installers = []
    current_installer = None
    in_installers = False
    in_switches = False
    
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            continue
            
        leading_spaces = len(line) - len(line.lstrip())
        
        # Check if leaving or entering installers block
        if stripped.startswith('Installers:'):
            in_installers = True
            continue
            
        if in_installers:
            if leading_spaces == 0 and not stripped.startswith('-') and ':' in stripped:
                key = stripped.split(':', 1)[0].strip()
                if key in ['PackageIdentifier', 'PackageVersion', 'ManifestType', 'ManifestVersion']:
                    in_installers = False
                    
        if not in_installers:
            continue
            
        if stripped.startswith('-'):
            if current_installer:
                installers.append(current_installer)
            current_installer = {}
            stripped = stripped[1:].strip()
            
        if current_installer is not None and ':' in stripped:
            parts = stripped.split(':', 1)
            key = parts[0].strip()
            val = parts[1].strip()
            
            if key == 'InstallerSwitches':
                in_switches = True
                current_installer['Switches'] = {}
                continue
                
            if in_switches:
                if key in ['Silent', 'SilentWithProgress', 'Interactive', 'Custom']:
                    current_installer['Switches'][key] = val.strip('"\'')
                    continue
                else:
                    in_switches = False
                    
            if not in_switches:
                current_installer[key] = val.strip('"\'')
                
    if current_installer:
        installers.append(current_installer)
        
    return installers

def select_best_installer(installers):
    if not installers:
        return None
        
    # Look for x64
    for inst in installers:
        if inst.get('Architecture') == 'x64':
            return inst
            
    # Look for x86 / Neutral / x86_64
    for inst in installers:
        if inst.get('Architecture') in ['x86', 'neutral', 'x86_64']:
            return inst
            
    # Fallback to first
    return installers[0]

def get_silent_arguments(installer_type, switches_dict=None):
    if switches_dict and switches_dict.get('Silent'):
        return switches_dict['Silent']
        
    inst_type_lower = (installer_type or "").lower()
    
    if 'msi' in inst_type_lower:
        return '/qn /norestart'
    elif 'wix' in inst_type_lower:
        return '/qn /norestart'
    elif 'inno' in inst_type_lower:
        return '/VERYSILENT /NORESTART /SP- /SUPPRESSMSGBOXES /NOCANCEL'
    elif 'nullsoft' in inst_type_lower or 'nsis' in inst_type_lower:
        return '/S'
    elif 'burn' in inst_type_lower or 'exe' in inst_type_lower:
        return '/quiet /norestart'
    else:
        return '/S'

def resolve_package_id_via_cli(partial_id):
    import subprocess
    import os
    
    if not partial_id:
        return partial_id
        
    # Check if ID has trailing ellipsis
    if '\u2026' not in partial_id and '...' not in partial_id:
        return partial_id
        
    clean_id = partial_id.replace('\u2026', '').replace('...', '').strip()
    try:
        cmd = ["winget", "show", clean_id]
        creationflags = 0x08000000 if os.name == 'nt' else 0
        env = os.environ.copy()
        # Use the same proxy URL builder as the rest of the app
        settings = db.get_settings()
        if settings.get("proxy_enabled", "0") == "1":
            host = settings.get("proxy_host", "").strip()
            port = settings.get("proxy_port", "").strip()
            user = settings.get("proxy_user", "").strip()
            pwd  = settings.get("proxy_password", "").strip()
            if host:
                purl = f"{host}:{port}" if port else host
                if user and pwd:
                    purl = f"{user}:{pwd}@{purl}"
                purl = f"http://{purl}"
                env["HTTPS_PROXY"] = purl
                env["HTTP_PROXY"] = purl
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
                if line.startswith("Identifier:") or line.startswith("Id:"):
                    resolved = line.split(":", 1)[1].strip()
                    logger.info(f"Resolved truncated ID '{partial_id}' to '{resolved}' via winget CLI.")
                    return resolved
    except Exception as e:
        logger.warning(f"Failed to resolve package ID '{partial_id}' via winget CLI: {str(e)}")
    return partial_id

def search_winget_local(query):
    import subprocess
    import os
    
    try:
        cmd = ["winget", "search", query, "--source", "winget"]
        creationflags = 0x08000000 if os.name == 'nt' else 0
        # Inject proxy env vars so winget can reach the internet if configured
        env = os.environ.copy()
        settings = db.get_settings()
        if settings.get("proxy_enabled", "0") == "1":
            host = settings.get("proxy_host", "").strip()
            port = settings.get("proxy_port", "").strip()
            user = settings.get("proxy_user", "").strip()
            pwd  = settings.get("proxy_password", "").strip()
            if host:
                purl = f"{host}:{port}" if port else host
                if user and pwd:
                    purl = f"{user}:{pwd}@{purl}"
                purl = f"http://{purl}"
                env["HTTPS_PROXY"] = purl
                env["HTTP_PROXY"] = purl
                logger.info(f"Running winget search via proxy: {purl}")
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
        if result.returncode != 0:
            return None
            
        lines = result.stdout.splitlines()
        header_idx = -1
        divider_idx = -1
        for idx, line in enumerate(lines):
            if "Name" in line and "Id" in line and "Version" in line:
                header_idx = idx
            elif header_idx != -1 and ("---" in line or "-" in line):
                divider_idx = idx
                break
                
        if header_idx == -1 or divider_idx == -1:
            return None
            
        header_line = lines[header_idx]
        name_pos = header_line.find("Name")
        id_pos = header_line.find("Id")
        version_pos = header_line.find("Version")
        match_pos = header_line.find("Match")
        source_pos = header_line.find("Source")
        
        if id_pos == -1 or version_pos == -1:
            return None
            
        results = []
        for line in lines[divider_idx + 1:]:
            if not line.strip():
                continue
            if len(line) <= id_pos:
                continue
                
            name = line[name_pos:id_pos].strip()
            
            id_val = line[id_pos:version_pos].strip()
            if id_val:
                id_val = id_val.split()[0]
                
            # Determine end of version column dynamically to avoid Match column pollution
            version_end = len(line)
            if match_pos != -1:
                version_end = match_pos
            elif source_pos != -1:
                version_end = source_pos
                
            version = line[version_pos:version_end].strip()
            if version:
                version = version.split()[0]
            
            if not id_val or not version:
                continue
                
            results.append({
                "id": id_val,
                "name": name,
                "publisher": id_val.split('.')[0] if '.' in id_val else name,
                "version": version,
                "homepage": "",
                "description": f"Local WinGet CLI result · {id_val}"
            })
        logger.info(f"Local winget search returned {len(results)} items.")
        return results
    except Exception as e:
        logger.warning(f"Local winget search failed: {str(e)}")
        return None

@app.route("/api/catalog/search-winget", methods=["GET"])
def search_winget():
    query = request.args.get("q", "").strip()
    if not query:
        return jsonify([])
        
    # Try local winget CLI first for up-to-date versions
    local_results = search_winget_local(query)
    if local_results is not None:
        return jsonify(local_results)
        
    # Fallback to winget.run API
    try:
        import urllib.request
        import urllib.parse
        import json
        
        url = f"https://api.winget.run/v2/packages?query={urllib.parse.quote(query)}"
        logger.info(f"Searching winget.run API fallback: {url}")
        
        opener = build_proxy_opener()
        req = urllib.request.Request(url, headers={'User-Agent': 'PatchMan-App/1.0'})
        with opener.open(req, timeout=10) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            
        packages = data.get("Packages", []) if isinstance(data, dict) else (data or [])
        results = []
        for pkg in packages:
            pkg_id = pkg.get("Id", "")
            if not pkg_id:
                continue
                
            latest = pkg.get("Latest", {}) or {}
            versions = pkg.get("Versions", [])
            latest_version = versions[0] if versions else "Unknown"
            
            results.append({
                "id": pkg_id,
                "name": latest.get("Name", pkg_id.split('.')[-1]),
                "publisher": latest.get("Publisher", pkg_id.split('.')[0]),
                "version": latest_version,
                "homepage": latest.get("Homepage", ""),
                "description": latest.get("Description", f"WinGet package · {pkg_id}")
            })
            
        return jsonify(results)
    except Exception as e:
        logger.error(f"Error searching winget packages fallback: {str(e)}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/catalog/winget-details", methods=["GET"])
def get_winget_details():
    package_id = request.args.get("id", "").strip()
    version = request.args.get("version", "").strip()
    
    if not package_id or not version:
        return jsonify({"success": False, "message": "Missing id or version"}), 400
        
    try:
        # Resolve truncated ID if necessary
        package_id = resolve_package_id_via_cli(package_id)
        
        # 1. Fetch manifest yaml
        yaml_content = fetch_winget_manifest(package_id, version)
        
        # 2. Parse installers
        installers = parse_manifest_installers(yaml_content)
        
        # 3. Select best installer
        best_installer = select_best_installer(installers)
        
        if not best_installer:
            return jsonify({"success": False, "message": "No suitable installer found in manifest"}), 404
            
        installer_url = best_installer.get("InstallerUrl")
        installer_type = best_installer.get("InstallerType")
        switches = best_installer.get("Switches", {})
        
        silent_args = get_silent_arguments(installer_type, switches)
        
        # Extract app name from the manifest if possible
        app_name = package_id.split('.')[-1]
        import re
        name_match = re.search(r'PackageName:\s*([^\n]+)', yaml_content)
        if name_match:
            app_name = name_match.group(1).strip().strip('"\'')
        else:
            name_match = re.search(r'Name:\s*([^\n]+)', yaml_content)
            if name_match:
                app_name = name_match.group(1).strip().strip('"\'')
                
        publisher_name = package_id.split('.')[0]
        pub_match = re.search(r'Publisher:\s*([^\n]+)', yaml_content)
        if pub_match:
            publisher_name = pub_match.group(1).strip().strip('"\'')
            
        # Default reg pattern
        escaped_name = re.escape(app_name)
        reg_pattern = f"^{escaped_name}.*$"
        
        return jsonify({
            "success": True,
            "id": package_id,
            "name": app_name,
            "publisher": publisher_name,
            "version": version,
            "installer_url": installer_url,
            "installer_type": installer_type,
            "silent_args": silent_args,
            "reg_pattern": reg_pattern
        })
    except Exception as e:
        logger.error(f"Error fetching winget details: {str(e)}")
        return jsonify({"success": False, "message": str(e)}), 500

# --- Run Flask server ---
if __name__ == "__main__":
    # We allow binding to port 5000 by default
    port = int(os.environ.get("PORT", 5000))
    logger.info(f"Starting PatchMan Web Service on port {port}...")
    app.run(host="0.0.0.0", port=port, debug=True)
