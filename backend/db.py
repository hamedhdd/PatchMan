import os
import sqlite3
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "patchman.db")

def get_db_connection():
    import re
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    
    def regexp(expr, item):
        if item is None:
            return False
        try:
            return re.search(expr, item, re.IGNORECASE) is not None
        except Exception:
            return False
            
    conn.create_function("REGEXP", 2, regexp)
    return conn

def init_db():
    """Initializes the SQLite database and creates all tables."""
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. Computers Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS computers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            dn TEXT,
            ou TEXT,
            os TEXT,
            last_seen TEXT,
            status TEXT DEFAULT 'Unknown',
            auto_update INTEGER DEFAULT 0
        )
    """)

    # 2. Software Catalog Table (Managed Third-Party Apps)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS software_catalog (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            reg_pattern TEXT NOT NULL,
            latest_version TEXT NOT NULL,
            install_type TEXT CHECK(install_type IN ('URL', 'Local')) NOT NULL,
            installer_path TEXT NOT NULL,
            silent_args TEXT NOT NULL,
            local_file TEXT,
            version_source TEXT,
            version_regex TEXT,
            winget_id TEXT
        )
    """)

    # 3. Installed Software Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS installed_software (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            computer_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            version TEXT NOT NULL,
            publisher TEXT,
            install_date TEXT,
            is_managed BOOLEAN DEFAULT 0,
            status TEXT DEFAULT 'Unknown',
            FOREIGN KEY (computer_id) REFERENCES computers (id) ON DELETE CASCADE,
            UNIQUE(computer_id, name)
        )
    """)

    # 4. Deployment/Scan Jobs Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS deploy_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_type TEXT NOT NULL,          -- 'Scan' or 'Install'
            target_type TEXT NOT NULL,       -- 'Computer', 'OU', or 'All'
            target_name TEXT NOT NULL,       -- e.g., 'PC-01' or 'OU=Sales,DC=domain,DC=local'
            status TEXT NOT NULL DEFAULT 'Pending', -- 'Pending', 'Running', 'Success', 'Failed'
            start_time TEXT,
            end_time TEXT,
            logs TEXT
        )
    """)

    # 5. Settings Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)

    # Commit initial tables
    conn.commit()

    # Database Schema Migrations (for pre-existing databases)
    try:
        cursor.execute("ALTER TABLE computers ADD COLUMN auto_update INTEGER DEFAULT 0")
        conn.commit()
    except sqlite3.OperationalError:
        pass # Column already exists

    try:
        cursor.execute("ALTER TABLE software_catalog ADD COLUMN local_file TEXT")
        conn.commit()
    except sqlite3.OperationalError:
        pass # Column already exists

    try:
        cursor.execute("ALTER TABLE software_catalog ADD COLUMN version_source TEXT")
        cursor.execute("ALTER TABLE software_catalog ADD COLUMN version_regex TEXT")
        conn.commit()
    except sqlite3.OperationalError:
        pass # Columns already exist

    try:
        cursor.execute("ALTER TABLE software_catalog ADD COLUMN winget_id TEXT")
        conn.commit()
    except sqlite3.OperationalError:
        pass # Column already exists

    # Proxy settings migration: insert defaults if keys not present
    proxy_defaults = [
        ("proxy_enabled", "0"),
        ("proxy_host", ""),
        ("proxy_port", ""),
        ("proxy_user", ""),
        ("proxy_password", "")
    ]
    for key, default_val in proxy_defaults:
        cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, default_val))
    conn.commit()

    # Clean up/rename old catalog names to remove version/architecture
    rename_mapping = {
        "Google Chrome (x64)": "Google Chrome",
        "Mozilla Firefox (x64)": "Mozilla Firefox",
        "Notepad++ (x64)": "Notepad++",
        "7-Zip (x64)": "7-Zip",
        "VLC Media Player (x64)": "VLC Media Player",
        "Git for Windows (x64)": "Git for Windows",
        "WinRAR (x64)": "WinRAR",
        "Microsoft Teams (Work/School)": "Microsoft Teams"
    }
    for old_name, new_name in rename_mapping.items():
        try:
            # Check if new name already exists, if so, delete the old one to avoid conflict
            cursor.execute("SELECT id FROM software_catalog WHERE name = ?", (new_name,))
            if cursor.fetchone():
                cursor.execute("DELETE FROM software_catalog WHERE name = ?", (old_name,))
            else:
                cursor.execute("UPDATE software_catalog SET name = ? WHERE name = ?", (new_name, old_name))
        except Exception:
            pass
    conn.commit()

    # Pre-seed settings if empty
    cursor.execute("SELECT COUNT(*) FROM settings")
    if cursor.fetchone()[0] == 0:
        default_settings = [
            ("ad_server", "domaincontroller.domain.local"),
            ("ad_domain", "domain.local"),
            ("ad_user", "administrator@domain.local"),
            ("ad_password", ""),
            ("ad_base_dn", "DC=domain,DC=local"),
            ("installer_dir", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "installers")),
            ("max_concurrent_jobs", "5"),
            ("proxy_enabled", "0"),
            ("proxy_host", ""),
            ("proxy_port", ""),
            ("proxy_user", ""),
            ("proxy_password", "")
        ]
        cursor.executemany("INSERT INTO settings (key, value) VALUES (?, ?)", default_settings)

    # Pre-seed software catalog definitions
    default_catalog = [
        (
            "Google Chrome",
            r"^Google Chrome$",
            "125.0.6422.142",
            "URL",
            "https://dl.google.com/chrome/install/googlechromestandaloneenterprise64.msi",
            "/qn /norestart",
            None,
            None,
            None,
            "Google.Chrome"
        ),
        (
            "Mozilla Firefox",
            r"^Mozilla Firefox .* \(x64 [a-z\-]+\)$",
            "126.0",
            "URL",
            "https://download.mozilla.org/?product=firefox-msi-latest-ssl&os=win64&lang=en-US",
            "/qn /norestart",
            None,
            None,
            None,
            "Mozilla.Firefox"
        ),
        (
            "Zoom",
            r"^Zoom$",
            "6.0.10.37000",
            "URL",
            "https://zoom.us/client/latest/ZoomInstallerFull.msi",
            "/qn /norestart",
            None,
            None,
            None,
            "Zoom.Zoom"
        ),
        (
            "Notepad++",
            r"^Notepad\+\+ \(64-bit x64\)$",
            "8.6.7",
            "URL",
            "https://github.com/notepad-plus-plus/notepad-plus-plus/releases/download/v{version}/npp.{version}.Installer.x64.exe",
            "/S",
            None,
            None,
            None,
            "Notepad++.Notepad++"
        ),
        (
            "7-Zip",
            r"^7-Zip (?:[0-9\.]+) \(x64(?: edition)?\)$",
            "24.08",
            "URL",
            "https://7-zip.org/a/7z{version_nodots}-x64.msi",
            "/qn /norestart",
            None,
            None,
            None,
            "7zip.7zip"
        ),
        (
            "Adobe Acrobat Reader",
            r"^Adobe Acrobat Reader.*$",
            "24.002.20857",
            "URL",
            "https://ardownload2.adobe.com/pub/adobe/reader/win/AcrobatDC/{version_nodots}/AcroRdrDC{version_nodots}_en_US.exe",
            "/sAll /rs /ini=\"\" /sPB",
            None,
            None,
            None,
            "Adobe.Acrobat.Reader.64-bit"
        ),
        (
            "VLC Media Player",
            r"^VLC media player.*$",
            "3.0.21",
            "URL",
            "https://get.videolan.org/vlc/{version}/win64/vlc-{version}-win64.exe",
            "/S",
            None,
            None,
            None,
            "VideoLAN.VLC"
        ),
        (
            "Git for Windows",
            r"^Git version [0-9\.]+$",
            "2.45.2",
            "URL",
            "https://github.com/git-for-windows/git/releases/download/v{version}.windows.1/Git-{version}-64-bit.exe",
            "/VERYSILENT /NORESTART /NOCANCEL /SP- /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS",
            None,
            None,
            None,
            "Git.Git"
        ),
        (
            "WinRAR",
            r"^WinRAR [0-9\.]+ \(64-bit\)$",
            "7.01",
            "URL",
            "https://www.rarlab.com/rar/winrar-x64-{version_nodots}.exe",
            "/S",
            None,
            None,
            None,
            "RARLab.WinRAR"
        ),
        (
            "Microsoft Teams",
            r"^Microsoft Teams.*$",
            "24124.3102.2909.1120",
            "URL",
            "https://statics.teams.cdn.office.net/production-windows-x64/enterprise/teamsbootstrapper.exe",
            "-p",
            None,
            None,
            None,
            "Microsoft.Teams"
        )
    ]

    cursor.execute("SELECT COUNT(*) FROM software_catalog")
    if cursor.fetchone()[0] == 0:
        cursor.executemany(
            "INSERT INTO software_catalog (name, reg_pattern, latest_version, install_type, installer_path, silent_args, local_file, version_source, version_regex, winget_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            default_catalog
        )
    else:
        # Update existing pre-seeded entries with dynamic patterns, paths, and sources
        for item in default_catalog:
            cursor.execute(
                """UPDATE software_catalog 
                   SET reg_pattern = ?, installer_path = ?, version_source = ?, version_regex = ?, winget_id = ? 
                   WHERE name = ?""",
                (item[1], item[4], item[7], item[8], item[9], item[0])
            )

    conn.commit()
    conn.close()

# Database Helper Functions

def get_settings():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT key, value FROM settings")
    settings = {row["key"]: row["value"] for row in cursor.fetchall()}
    conn.close()
    return settings

def update_settings(settings_dict):
    conn = get_db_connection()
    cursor = conn.cursor()
    for key, value in settings_dict.items():
        cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))
    conn.commit()
    conn.close()

def add_computer(name, dn, ou, os_name):
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    cursor.execute(
        """INSERT INTO computers (name, dn, ou, os, last_seen) 
           VALUES (?, ?, ?, ?, ?) 
           ON CONFLICT(name) DO UPDATE SET dn=excluded.dn, ou=excluded.ou, os=excluded.os, last_seen=excluded.last_seen""",
        (name, dn, ou, os_name, now)
    )
    conn.commit()
    conn.close()

def get_computers():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM computers ORDER BY name ASC")
    computers = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return computers

def get_computer_by_name(name):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM computers WHERE name = ?", (name,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def get_software_catalog():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM software_catalog ORDER BY name ASC")
    catalog = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return catalog

def add_catalog_item(name, reg_pattern, latest_version, install_type, installer_path, silent_args, winget_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """INSERT INTO software_catalog (name, reg_pattern, latest_version, install_type, installer_path, silent_args, winget_id)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (name, reg_pattern, latest_version, install_type, installer_path, silent_args, winget_id)
    )
    conn.commit()
    conn.close()

def update_catalog_item(item_id, name, reg_pattern, latest_version, install_type, installer_path, silent_args, winget_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """UPDATE software_catalog 
           SET name=?, reg_pattern=?, latest_version=?, install_type=?, installer_path=?, silent_args=?, winget_id=?
           WHERE id=?""",
        (name, reg_pattern, latest_version, install_type, installer_path, silent_args, winget_id, item_id)
    )
    conn.commit()
    conn.close()

def delete_catalog_item(item_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM software_catalog WHERE id=?", (item_id,))
    conn.commit()
    conn.close()

def is_third_party_non_wsus(name, publisher):
    """
    Checks if a scanned application name and publisher identify it as a third-party
    app that is NOT included in WSUS (which covers OS/framework updates, driver packages).
    """
    name_lower = name.lower()
    pub_lower = (publisher or "").lower()
    
    # Exclude operating system updates, patches, KB numbers, hotfixes
    os_keywords = [
        "security update", "update for", "hotfix", "kb[0-9]", "service pack", 
        "language pack", "cumulative update", "malicious software removal"
    ]
    import re
    if any(re.search(kw, name_lower) for kw in os_keywords):
        return False
        
    # Exclude Microsoft system libraries, runtime frameworks, and updates
    if "microsoft" in pub_lower:
        exclude_keywords = [
            "visual c++", "redistributable", ".net", "framework", "update", 
            "kb[0-9]", "windows", "silverlight", "sql server", "directx", 
            "language pack", "driver", "hotfix", "security update"
        ]
        if any(re.search(r'\b' + re.escape(kw) + r'\b', name_lower) for kw in exclude_keywords) or any(kw in name_lower for kw in exclude_keywords):
            return False
        if name_lower.startswith("microsoft ") and ("update" in name_lower or "service" in name_lower or "engine" in name_lower or "diagnostics" in name_lower):
            return False

    # Exclude common hardware driver publishers
    drivers_publishers = [
        "intel", "amd", "nvidia", "realtek", "atheros", "broadcom", "lenovo", 
        "dell", "hp", "vmware", "synaptics", "asus", "gigabyte", "logitech",
        "conexant", "alps", "elantech", "qualcomm", "mediatek"
    ]
    if any(pub in pub_lower for pub in drivers_publishers):
        return False
        
    # Exclude generic driver keywords
    driver_name_keywords = [
        "driver", "graphics", "audio", "wireless", "ethernet", "chipset", 
        "bluetooth", "touchpad", "sata", "ahci", "raid", "controller", "firmware"
    ]
    if any(kw in name_lower for kw in driver_name_keywords):
        return False
        
    return True

def save_installed_software(computer_id, software_list):
    """
    Saves or updates the list of installed software for a specific computer.
    software_list should be a list of dicts: [{'name': ..., 'version': ..., 'publisher': ..., 'install_date': ...}]
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Begin transaction
    try:
        # Load catalog patterns to identify managed software
        cursor.execute("SELECT name, reg_pattern, latest_version FROM software_catalog")
        catalog_items = [dict(row) for row in cursor.fetchall()]
        
        # Keep track of software names currently processed so we can delete old ones
        current_names = []

        for app in software_list:
            app_name = app['name']
            app_version = app['version']
            app_pub = app.get('publisher', '')
            app_date = app.get('install_date', '')
            
            # Check if this app matches any catalog pattern
            is_managed = 0
            status = 'Unmanaged'
            
            import re
            for cat in catalog_items:
                try:
                    if re.search(cat['reg_pattern'], app_name, re.IGNORECASE):
                        is_managed = 1
                        # Compare versions
                        # Simple comparison: if versions differ, mark as Outdated, else Up-to-date
                        # We strip whitespace for clean comparison
                        if app_version.strip() == cat['latest_version'].strip():
                            status = 'Up-to-date'
                        else:
                            status = 'Outdated'
                        break
                except re.error:
                    # Invalid regex in database catalog item, default to unmanaged
                    pass
            
            # If the app is unmanaged, check if it should be auto-cataloged
            if is_managed == 0:
                if is_third_party_non_wsus(app_name, app_pub):
                    try:
                        # Auto-insert into software_catalog
                        reg_pattern = f"^{re.escape(app_name)}$"
                        cursor.execute(
                            """INSERT INTO software_catalog (name, reg_pattern, latest_version, install_type, installer_path, silent_args)
                               VALUES (?, ?, ?, 'Local', '', '/S')""",
                            (app_name, reg_pattern, app_version)
                        )
                        # Immediately mark as managed and compliant for this scan
                        is_managed = 1
                        status = 'Up-to-date'
                        
                        # Add to local catalog_items so subsequent scans or apps match it
                        catalog_items.append({
                            'name': app_name,
                            'reg_pattern': reg_pattern,
                            'latest_version': app_version
                        })
                    except sqlite3.IntegrityError:
                        pass # App might exist in DB already, skip auto-cataloging
            
            cursor.execute(
                """INSERT INTO installed_software (computer_id, name, version, publisher, install_date, is_managed, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(computer_id, name) DO UPDATE 
                   SET version=excluded.version, publisher=excluded.publisher, install_date=excluded.install_date, 
                       is_managed=excluded.is_managed, status=excluded.status""",
                (computer_id, app_name, app_version, app_pub, app_date, is_managed, status)
            )
            current_names.append(app_name)
        
        # Delete software that is no longer installed on the target machine
        if current_names:
            placeholders = ', '.join('?' for _ in current_names)
            cursor.execute(
                f"DELETE FROM installed_software WHERE computer_id = ? AND name NOT IN ({placeholders})",
                [computer_id] + current_names
            )
        else:
            cursor.execute("DELETE FROM installed_software WHERE computer_id = ?", (computer_id,))

        # Update computer status to Online since we successfully reached it
        cursor.execute("UPDATE computers SET status = 'Online', last_seen = ? WHERE id = ?", 
                       (datetime.now().isoformat(), computer_id))
        
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def get_installed_software(computer_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    if computer_id:
        cursor.execute("SELECT * FROM installed_software WHERE computer_id = ? ORDER BY is_managed DESC, name ASC", (computer_id,))
    else:
        cursor.execute("SELECT * FROM installed_software ORDER BY name ASC")
    software = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return software

def create_job(job_type, target_type, target_name):
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    cursor.execute(
        """INSERT INTO deploy_jobs (job_type, target_type, target_name, status, start_time, logs)
           VALUES (?, ?, ?, 'Pending', ?, '')""",
        (job_type, target_type, target_name, now)
    )
    job_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return job_id

def update_job_status(job_id, status, log_message=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    if log_message:
        # Append log message
        cursor.execute("SELECT logs FROM deploy_jobs WHERE id = ?", (job_id,))
        current_logs = cursor.fetchone()["logs"] or ""
        new_logs = current_logs + "\n" + log_message
        
        if status in ("Success", "Failed"):
            cursor.execute(
                "UPDATE deploy_jobs SET status = ?, end_time = ?, logs = ? WHERE id = ?",
                (status, now, new_logs, job_id)
            )
        else:
            cursor.execute(
                "UPDATE deploy_jobs SET status = ?, logs = ? WHERE id = ?",
                (status, new_logs, job_id)
            )
    else:
        if status in ("Success", "Failed"):
            cursor.execute(
                "UPDATE deploy_jobs SET status = ?, end_time = ? WHERE id = ?",
                (status, now, job_id)
            )
        else:
            cursor.execute(
                "UPDATE deploy_jobs SET status = ? WHERE id = ?",
                (status, job_id)
            )
    conn.commit()
    conn.close()

def get_jobs(limit=50):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM deploy_jobs ORDER BY id DESC LIMIT ?", (limit,))
    jobs = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jobs

def get_job_by_id(job_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM deploy_jobs WHERE id = ?", (job_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def update_computer_settings(computer_id, auto_update):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE computers SET auto_update = ? WHERE id = ?", (auto_update, computer_id))
    conn.commit()
    conn.close()

def update_catalog_local_file(item_id, local_file):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE software_catalog SET local_file = ? WHERE id = ?", (local_file, item_id))
    conn.commit()
    conn.close()

def update_catalog_item_version(item_id, latest_version):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE software_catalog SET latest_version = ? WHERE id = ?", (latest_version, item_id))
    conn.commit()
    conn.close()

# Initialize db if running directly
if __name__ == "__main__":
    print(f"Initializing database at {DB_PATH}...")
    init_db()
    print("Database initialized successfully.")
