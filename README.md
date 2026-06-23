# 🛠️ PatchMan

> **Agentless Active Directory Patch Management & Software Deployer**

PatchMan is a modern, lightweight, agentless patch management solution designed for Active Directory environments. It enables sysadmins to scan domain-joined Windows computers, discover installed software, track version compliance against a centralized catalog, and deploy patches remotely—all **without installing any local agent** on the target endpoints.

---

## 🚀 Key Features

*   **Agentless Architecture:** Deploys patches and scans client machines using native Windows administrative features: **SMB (Admin Shares `C$`)** and **WMI (DCOM)**.
*   **Active Directory Integration:** Syncs computer accounts and Organization Units (OUs) directly via LDAP from your Domain Controller.
*   **Centralized Managed Catalog:** Define software deployment patterns, versions, silent installation arguments, and installer sources.
*   **WinGet Integration:** Search, parse, and download application installers directly from the official Microsoft WinGet repository, complete with automatically extracted silent arguments.
*   **WMI Deployment Engine:** Copies installers securely over SMB to client systems and executes them under the high-privilege **SYSTEM** context using temporary Scheduled Tasks.
*   **Real-time Job Logs:** Track background operations (AD syncs, client scans, deployments) with live, console-like status tracking and post-installation log verification.
*   **Modern Web UI:** A premium responsive dashboard showing real-time network compliance, online/offline status, and common outdated application statistics.

---

## 📐 Architecture Overview

```mermaid
graph TD
    A[Web Frontend / Admins] -->|HTTP REST API| B[Flask Backend App]
    B -->|Local State| C[(SQLite database: patchman.db)]
    B -->|Background Task Thread| D[Worker Engine]
    D -->|LDAP Queries| E[Active Directory / Domain Controller]
    D -->|SMB File Copy| F[Client Windows PC]
    D -->|WMI Remote Execution| F
    D -->|WinGet Manifest / API| G[WinGet / Internet]
```

### How Deployment Works (Step-by-Step)
1. **Acquire Installer:** The backend retrieves the latest version installer (EXE or MSI) from the local storage or downloads it from a URL.
2. **Transfer Installer:** The file is copied to the target machine's temp directory over SMB (`\\computer\C$\Windows\Temp\PatchMan`).
3. **Execute Process:** WMI DCOM is used to instantiate a high-privilege temporary Scheduled Task running as `SYSTEM` on the client PC.
4. **Log & Verify:** The remote process writes its installation log to a file, which the worker reads back over SMB. Finally, a registry scan is run to confirm the application was updated.

---

## 🛠️ Prerequisites & Requirements

### On the Server (Hosting PatchMan)
*   **Windows OS** (required for WMI/DCOM Active Directory automation using the `pywin32` library).
*   **Python 3.8+**
*   **Python packages:**
    *   `Flask`
    *   `pywin32` (provides `win32com` client)
    *   `pyasn1` / `ldap3` (or LDAP libraries used in AD discovery)

### On the Client Endpoints (Target Computers)
*   **Network Access:** Ports `135` (RPC/WMI), `445` (SMB), and dynamic DCOM ports open from the PatchMan server.
*   **Admin Shares:** Enable Administrative Shares (`C$`).
*   **Credentials:** Domain Administrator account or local Administrator account with network access rights.

---

## 📁 Project Structure

```
PatchMan/
├── backend/
│   ├── app.py              # Flask Web Server & REST API endpoints
│   ├── db.py               # SQLite database initializer & query interface
│   ├── ad_scanner.py       # Active Directory LDAP computer discovery logic
│   ├── wmi_scanner.py      # Client registry scanner over WMI
│   ├── wmi_deployer.py     # SMB copy, remote WMI scheduled task installer & verifier
│   ├── worker.py           # Background queue and execution loop thread
│   └── installer_cache/    # Local server cache folder for downloaded apps (Git ignored)
├── frontend/
│   ├── static/             # Assets, Stylesheets, and Frontend JS code
│   └── templates/          # HTML Templates (index.html)
└── .gitignore              # Configured Git exclusion patterns
```

---

## 💻 Setup & Installation

### 1. Clone the repository
```bash
git clone https://github.com/hamedhdd/PatchMan.git
cd PatchMan
```

### 2. Configure Python Virtual Environment (Recommended)
```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```
*(Ensure `requirements.txt` includes `Flask`, `pywin32`, and other dependencies).*

### 3. Run the Server
Simply execute the main application script:
```bash
python -m backend.app
```
By default, the server will bind to port `5000` (or as configured in `backend/app.py`). Open your browser to `http://localhost:5000`.

---

## ⚙️ Configuration Settings in Web App
Once running, navigate to the **Settings** panel in the web interface to configure:
*   **AD Domain / LDAP URL:** Domain name and connection parameters.
*   **Active Directory Credentials:** Username and password used to perform WMI connection and SMB transfers.
*   **Installer Directory:** Local server folder for custom local installers.
*   **Proxy Settings:** Configure HTTP/HTTPS proxy to allow the server to fetch version checks and download WinGet installers on restricted networks.

---

## 🤝 Contributing
Contributions are welcome! Please open an issue or submit a pull request with any improvements or fixes.

---

## 📄 License
This project is licensed under the MIT License.
