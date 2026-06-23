// App State
let complianceChart = null;
let currentActiveSection = 'dashboard';
let logPollerInterval = null;
let selectedJobId = null;

// DOM Elements
const sections = {
    dashboard: document.getElementById('section-dashboard'),
    explorer: document.getElementById('section-explorer'),
    catalog: document.getElementById('section-catalog'),
    jobs: document.getElementById('section-jobs'),
    settings: document.getElementById('section-settings')
};

const navItems = {
    dashboard: document.getElementById('nav-dashboard'),
    explorer: document.getElementById('nav-explorer'),
    catalog: document.getElementById('nav-catalog'),
    jobs: document.getElementById('nav-jobs'),
    settings: document.getElementById('nav-settings')
};

// Initialize Application
document.addEventListener('DOMContentLoaded', () => {
    initRouter();
    initEventListeners();
    loadDashboardStats();
    loadCatalog();
    loadJobs();
    loadSettings();
});

// --- SPA Router ---
function initRouter() {
    const handleRoute = () => {
        let hash = window.location.hash.substring(1) || 'dashboard';
        if (!sections[hash]) hash = 'dashboard';
        
        // Switch section visibility
        Object.keys(sections).forEach(key => {
            if (key === hash) {
                sections[key].style.display = 'block';
                navItems[key].classList.add('active');
            } else {
                sections[key].style.display = 'none';
                navItems[key].classList.remove('active');
            }
        });

        // Set header title
        const titles = {
            dashboard: "System Dashboard",
            explorer: "Active Directory Explorer",
            catalog: "Third-Party Software Catalog",
            jobs: "Task Execution Logs",
            settings: "AD Integration Settings"
        };
        document.getElementById('page-title').textContent = titles[hash];
        currentActiveSection = hash;

        // Perform specific section loads
        if (hash === 'dashboard') {
            loadDashboardStats();
        } else if (hash === 'explorer') {
            loadADTree();
        } else if (hash === 'catalog') {
            loadCatalog();
        } else if (hash === 'jobs') {
            loadJobs();
        } else if (hash === 'settings') {
            loadSettings();
        }
    };

    window.addEventListener('hashchange', handleRoute);
    handleRoute(); // Call once on load
}

// Global Alert display
function showAlert(message, type = 'info') {
    const banner = document.getElementById('global-alert');
    const text = document.getElementById('global-alert-text');
    text.textContent = message;
    
    if (type === 'error') {
        banner.style.background = 'rgba(255, 42, 122, 0.1)';
        banner.style.borderColor = 'rgba(255, 42, 122, 0.25)';
        text.style.color = '#ffdce6';
    } else {
        banner.style.background = 'rgba(0, 242, 254, 0.1)';
        banner.style.borderColor = 'rgba(0, 242, 254, 0.25)';
        text.style.color = '#dcf9ff';
    }
    
    banner.style.display = 'flex';
    setTimeout(() => {
        banner.style.display = 'none';
    }, 8000);
}

/** Escapes HTML special characters to safely insert text into innerHTML. */
function escapeHtml(str) {
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function initEventListeners() {
    // Header Sync AD button
    document.getElementById('btn-sync-ad-header').addEventListener('click', triggerADSync);

    // Explorer Details Back Button
    document.getElementById('btn-close-computer-details').addEventListener('click', () => {
        document.getElementById('computer-details-view').style.display = 'none';
        document.getElementById('ou-details-view').style.display = 'block';
    });

    // Refresh AD Tree button
    document.getElementById('btn-refresh-tree').addEventListener('click', loadADTree);

    // Scan OU button
    document.getElementById('btn-scan-ou').addEventListener('click', () => {
        const dn = document.getElementById('selected-ou-dn').textContent;
        const name = document.getElementById('selected-ou-name').textContent;
        if (dn && name !== 'Select an OU container') {
            triggerScan('OU', dn);
        }
    });

    // Settings form save
    document.getElementById('settings-form').addEventListener('submit', saveSettings);

    // Proxy toggle show/hide
    const proxyToggle = document.getElementById('proxy_enabled');
    const proxyFields = document.getElementById('proxy-fields');
    proxyToggle.addEventListener('change', () => {
        proxyFields.style.display = proxyToggle.checked ? 'block' : 'none';
    });

    // Proxy save button
    document.getElementById('btn-save-proxy').addEventListener('click', saveProxySettings);

    // Check for Updates action
    document.getElementById('btn-check-updates').addEventListener('click', triggerCatalogUpdate);

    // Catalog modal actions
    document.getElementById('btn-add-catalog-item').addEventListener('click', () => {
        showCatalogModal();
    });
    document.getElementById('btn-close-modal').addEventListener('click', closeCatalogModal);
    document.getElementById('catalog-form').addEventListener('submit', saveCatalogItem);
    
    // Switch Installer Source Label dynamically in modal
    document.getElementById('catalog_install_type').addEventListener('change', (e) => {
        const label = document.getElementById('label-installer-path');
        const input = document.getElementById('catalog_installer_path');
        if (e.target.value === 'URL') {
            label.textContent = 'Installer URL (Direct CDN Link)';
            input.placeholder = 'https://dl.google.com/chrome/install/googlechromestandaloneenterprise64.msi';
        } else {
            label.textContent = 'Local File Name (Uploaded to Server)';
            input.placeholder = 'npp.8.6.7.Installer.x64.exe';
        }
    });

    // Catalog tab toggle
    document.getElementById('tab-btn-catalog').addEventListener('click', () => {
        document.getElementById('tab-btn-catalog').classList.add('active');
        document.getElementById('tab-btn-upload').classList.remove('active');
        document.getElementById('tab-btn-winget').classList.remove('active');
        document.getElementById('tab-content-catalog').style.display = 'block';
        document.getElementById('tab-content-upload').style.display = 'none';
        document.getElementById('tab-content-winget').style.display = 'none';
    });
    document.getElementById('tab-btn-upload').addEventListener('click', () => {
        document.getElementById('tab-btn-catalog').classList.remove('active');
        document.getElementById('tab-btn-upload').classList.add('active');
        document.getElementById('tab-btn-winget').classList.remove('active');
        document.getElementById('tab-content-catalog').style.display = 'none';
        document.getElementById('tab-content-upload').style.display = 'block';
        document.getElementById('tab-content-winget').style.display = 'none';
        initUploadDropzone();
    });
    document.getElementById('tab-btn-winget').addEventListener('click', () => {
        document.getElementById('tab-btn-catalog').classList.remove('active');
        document.getElementById('tab-btn-upload').classList.remove('active');
        document.getElementById('tab-btn-winget').classList.add('active');
        document.getElementById('tab-content-catalog').style.display = 'none';
        document.getElementById('tab-content-upload').style.display = 'none';
        document.getElementById('tab-content-winget').style.display = 'block';
        initWinGetSearch();
    });

    // --- Search bar filters ---
    document.getElementById('search-computers').addEventListener('input', () => {
        filterTable('search-computers', 'table-computers-body', [0, 1]);
    });
    document.getElementById('search-software').addEventListener('input', filterSoftwareTable);
    document.getElementById('hide-microsoft-sw').addEventListener('change', filterSoftwareTable);
    document.getElementById('search-catalog').addEventListener('input', () => {
        filterTable('search-catalog', 'table-catalog-body', [0]);
    });
}

// --- Table Filter Helpers ---

/**
 * Generic live filter: shows/hides rows based on whether any of the given
 * column indexes contain the search query (case-insensitive).
 */
function filterTable(searchInputId, tbodyId, colIndexes) {
    const query = document.getElementById(searchInputId).value.toLowerCase().trim();
    const rows = document.getElementById(tbodyId).querySelectorAll('tr');
    rows.forEach(row => {
        const text = colIndexes.map(i => (row.cells[i] ? row.cells[i].textContent : '')).join(' ').toLowerCase();
        row.style.display = (!query || text.includes(query)) ? '' : 'none';
    });
}

/**
 * Software inventory filter: combines text search across name+publisher columns
 * with the "Hide Microsoft" checkbox (col 2 = Publisher).
 */
function filterSoftwareTable() {
    const query = document.getElementById('search-software').value.toLowerCase().trim();
    const hideMicrosoft = document.getElementById('hide-microsoft-sw').checked;
    const rows = document.getElementById('table-software-body').querySelectorAll('tr');
    rows.forEach(row => {
        if (!row.cells || row.cells.length < 3) { row.style.display = ''; return; }
        const name = (row.cells[0] ? row.cells[0].textContent : '').toLowerCase();
        const publisher = (row.cells[2] ? row.cells[2].textContent : '').toLowerCase();
        const matchesSearch = !query || name.includes(query) || publisher.includes(query);
        const isMicrosoft = publisher.includes('microsoft');
        row.style.display = (matchesSearch && !(hideMicrosoft && isMicrosoft)) ? '' : 'none';
    });
}

function loadDashboardStats() {
    fetch('/api/dashboard-stats')
        .then(res => res.json())
        .then(stats => {
            document.getElementById('stat-total').textContent = stats.total_computers;
            document.getElementById('stat-compliant').textContent = stats.compliant;
            document.getElementById('stat-outdated').textContent = stats.non_compliant;
            document.getElementById('stat-never-scanned').textContent = stats.never_scanned;

            // Render Chart
            renderComplianceChart(stats.compliant, stats.non_compliant, stats.never_scanned);

            // Render Outdated Apps List
            const list = document.getElementById('outdated-apps-list');
            list.innerHTML = '';
            
            if (stats.common_outdated.length === 0) {
                list.innerHTML = '<div class="empty-state">All scanned computers are fully patched!</div>';
                return;
            }

            stats.common_outdated.forEach(app => {
                // Calculate percentage relative to total computers
                const pct = stats.total_computers > 0 ? (app.count / stats.total_computers) * 100 : 0;
                
                const item = document.createElement('div');
                item.className = 'outdated-app-item';
                item.innerHTML = `
                    <div class="app-info-row">
                        <span class="app-name-label">${app.name}</span>
                        <span class="app-count-badge">${app.count} Outdated</span>
                    </div>
                    <div class="progress-bar-bg">
                        <div class="progress-bar-fill" style="width: ${pct}%;"></div>
                    </div>
                `;
                list.appendChild(item);
            });
        })
        .catch(err => {
            console.error("Error loading dashboard statistics:", err);
        });
}

function renderComplianceChart(compliant, outdated, neverScanned) {
    const ctx = document.getElementById('compliance-chart').getContext('2d');
    
    if (complianceChart) {
        complianceChart.destroy();
    }

    // If zero across all, add default values
    if (compliant === 0 && outdated === 0 && neverScanned === 0) {
        neverScanned = 1; // display empty
    }

    complianceChart = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: ['Compliant', 'Outdated', 'Never Scanned'],
            datasets: [{
                data: [compliant, outdated, neverScanned],
                backgroundColor: [
                    '#00ff87', // Neon Emerald
                    '#ff2a7a', // Neon Pink
                    '#5e6b7c'  // Slate Gray
                ],
                borderColor: '#171923',
                borderWidth: 2,
                hoverOffset: 4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    position: 'bottom',
                    labels: {
                        color: '#f7f9fa',
                        font: {
                            family: 'Inter',
                            size: 12
                        },
                        padding: 16
                    }
                }
            },
            cutout: '70%'
        }
    });
}

// --- Active Directory Explorer & Tree View ---
function loadADTree() {
    const treeRoot = document.getElementById('ad-tree-root');
    treeRoot.innerHTML = '<div class="loading-spinner"></div>';

    fetch('/api/computers')
        .then(res => res.json())
        .then(computers => {
            if (computers.length === 0) {
                treeRoot.innerHTML = '<div class="empty-state">No computers found. Run AD Sync.</div>';
                return;
            }
            
            // Build tree hierarchy from computer OUs
            const treeData = buildTreeHierarchy(computers);
            
            // Render tree DOM
            treeRoot.innerHTML = '';
            renderTreeNode(treeRoot, treeData);
        })
        .catch(err => {
            console.error("Error building AD Tree:", err);
            treeRoot.innerHTML = '<div class="empty-state">Failed to load Active Directory trees.</div>';
        });
}

function buildTreeHierarchy(computers) {
    const root = {
        name: "Domain Root",
        dn: "",
        children: {},
        computers: []
    };

    computers.forEach(comp => {
        const ou = comp.ou; // e.g. "OU=Sales,DC=domain,DC=local" or "CN=Computers,DC=domain,DC=local"
        if (!ou) {
            root.computers.push(comp);
            return;
        }

        // Split DN into parts: ["OU=Sales", "DC=domain", "DC=local"]
        // We reverse them to start from root: ["DC=local", "DC=domain", "OU=Sales"]
        const parts = ou.split(',').reverse();
        
        let currentLevel = root;
        let runningDn = "";

        parts.forEach((part, index) => {
            // Keep track of full DN for this node path
            runningDn = index === 0 ? part : `${part},${runningDn}`;
            
            // Skip domain components (DC=...) in representation, but preserve root
            if (part.startsWith('DC=')) {
                root.dn = runningDn; // Set domain root DN
                return;
            }

            if (!currentLevel.children[part]) {
                currentLevel.children[part] = {
                    name: part.split('=')[1],
                    dn: runningDn,
                    children: {},
                    computers: []
                };
            }
            currentLevel = currentLevel.children[part];
        });

        // Add computer to the leaf node
        currentLevel.computers.push(comp);
    });

    return root;
}

function renderTreeNode(parentElement, nodeData) {
    // Render this node's folder
    const nodeElement = document.createElement('div');
    nodeElement.className = 'tree-node';

    const titleElement = document.createElement('div');
    titleElement.className = 'tree-node-title';
    titleElement.dataset.dn = nodeData.dn;
    titleElement.dataset.name = nodeData.name;
    
    titleElement.innerHTML = `
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>
        <span>${nodeData.name}</span>
    `;

    titleElement.addEventListener('click', (e) => {
        e.stopPropagation();
        
        // Remove previous highlights
        document.querySelectorAll('.tree-node-title').forEach(el => el.classList.remove('selected'));
        titleElement.classList.add('selected');
        
        // Load details for this OU
        showOUDetails(nodeData.name, nodeData.dn, collectComputersInNode(nodeData));
    });

    nodeElement.appendChild(titleElement);

    // Render child sub-folders recursively
    const childrenKeys = Object.keys(nodeData.children);
    if (childrenKeys.length > 0 || nodeData.computers.length > 0) {
        const childrenContainer = document.createElement('div');
        childrenContainer.className = 'tree-node-children';
        
        // Subfolders
        childrenKeys.forEach(key => {
            renderTreeNode(childrenContainer, nodeData.children[key]);
        });
        
        // Computers leaf nodes (visual listing in tree, optional but good)
        nodeData.computers.forEach(comp => {
            const compLeaf = document.createElement('div');
            compLeaf.className = 'tree-node-title computer-leaf';
            compLeaf.innerHTML = `
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="3" width="20" height="14" rx="2" ry="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg>
                <span>${comp.name}</span>
                <span class="status-indicator ${comp.status.toLowerCase()}" style="margin-left:auto;"></span>
            `;
            compLeaf.addEventListener('click', (e) => {
                e.stopPropagation();
                showComputerDetails(comp);
            });
            childrenContainer.appendChild(compLeaf);
        });

        nodeElement.appendChild(childrenContainer);
    }

    parentElement.appendChild(nodeElement);
}

// Recursively traverse and collect all computers under an OU node
function collectComputersInNode(nodeData) {
    let list = [...nodeData.computers];
    Object.keys(nodeData.children).forEach(key => {
        list = list.concat(collectComputersInNode(nodeData.children[key]));
    });
    return list;
}

// Show Computers list inside right table of AD Explorer
function showOUDetails(ouName, ouDn, computers) {
    // Reset views
    document.getElementById('computer-details-view').style.display = 'none';
    document.getElementById('ou-details-view').style.display = 'block';

    document.getElementById('selected-ou-name').textContent = ouName;
    document.getElementById('selected-ou-dn').textContent = ouDn;
    document.getElementById('ou-actions').style.display = 'block';

    const tbody = document.getElementById('table-computers-body');
    tbody.innerHTML = '';

    if (computers.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="empty-table-state">No computers found in this Organizational Unit.</td></tr>';
        return;
    }

    computers.forEach(comp => {
        const tr = document.createElement('tr');
        
        let complianceBadge = '<span class="badge badge-pending">Never Scanned</span>';
        if (comp.compliance_status === 'Compliant') {
            complianceBadge = '<span class="badge badge-compliant">Compliant</span>';
        } else if (comp.compliance_status === 'Outdated') {
            complianceBadge = `<span class="badge badge-outdated">${comp.outdated_apps} Outdated</span>`;
        }

        const autoUpdateBadge = comp.auto_update === 1
            ? '<span class="badge badge-compliant">Active</span>'
            : '<span class="badge badge-pending">Off</span>';

        const scanTime = comp.last_seen ? new Date(comp.last_seen).toLocaleString() : 'Never';

        tr.innerHTML = `
            <td><strong>${comp.name}</strong></td>
            <td>${comp.os}</td>
            <td><span class="badge badge-pending ${comp.status.toLowerCase()}">${comp.status}</span></td>
            <td>${autoUpdateBadge}</td>
            <td>${complianceBadge}</td>
            <td>${scanTime}</td>
            <td>
                <button class="btn btn-secondary btn-icon-only" onclick="event.stopPropagation(); triggerSingleScan('${comp.name}')" title="Scan Registry">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
                </button>
            </td>
        `;
        
        tr.style.cursor = 'pointer';
        tr.addEventListener('click', () => showComputerDetails(comp));
        tbody.appendChild(tr);
    });
}

// Show specific Computer details (software list)
function showComputerDetails(comp) {
    document.getElementById('ou-details-view').style.display = 'none';
    document.getElementById('computer-details-view').style.display = 'block';

    document.getElementById('detail-computer-name').textContent = comp.name;
    document.getElementById('detail-computer-os').textContent = comp.os;

    // Reset scan button handler for this computer name
    const scanBtn = document.getElementById('btn-scan-computer');
    const newScanBtn = scanBtn.cloneNode(true);
    scanBtn.parentNode.replaceChild(newScanBtn, scanBtn);
    newScanBtn.addEventListener('click', () => triggerSingleScan(comp.name));

    // --- Custom searchable catalog picker ---
    const picker       = document.getElementById('catalog-picker');
    const pickerInput  = document.getElementById('catalog-picker-input');
    const pickerDrop   = document.getElementById('catalog-picker-dropdown');

    let allCatalogItems = [];

    function renderDropdown(items) {
        if (items.length === 0) {
            pickerDrop.innerHTML = '<div style="padding:10px 14px; font-size:12px; color:var(--text-muted);">No matches found</div>';
        } else {
            pickerDrop.innerHTML = items.map(item =>
                `<div class="picker-option" data-id="${item.id}" data-name="${escapeHtml(item.name)}"
                    style="padding:9px 14px; font-size:12px; cursor:pointer; color:var(--text-primary); transition:background 0.15s;"
                    onmouseover="this.style.background='rgba(255,255,255,0.07)'"
                    onmouseout="this.style.background=''">${escapeHtml(item.name)}</div>`
            ).join('');
            pickerDrop.querySelectorAll('.picker-option').forEach(el => {
                el.addEventListener('click', () => {
                    picker.dataset.selectedId   = el.dataset.id;
                    picker.dataset.selectedName = el.dataset.name;
                    pickerInput.value = el.dataset.name;
                    pickerDrop.style.display = 'none';
                });
            });
        }
    }

    // Open dropdown on focus / input
    pickerInput.oninput = () => {
        const q = pickerInput.value.toLowerCase();
        renderDropdown(q ? allCatalogItems.filter(i => i.name.toLowerCase().includes(q)) : allCatalogItems);
        pickerDrop.style.display = 'block';
        // Clear selection if user edits
        picker.dataset.selectedId   = '';
        picker.dataset.selectedName = '';
    };
    pickerInput.onfocus = () => {
        renderDropdown(allCatalogItems);
        pickerDrop.style.display = 'block';
    };

    // Close on outside click (use a fresh listener each time)
    const closePicker = (e) => {
        if (!picker.contains(e.target)) {
            pickerDrop.style.display = 'none';
            document.removeEventListener('mousedown', closePicker);
        }
    };
    pickerInput.addEventListener('focus', () => {
        document.addEventListener('mousedown', closePicker);
    });

    // Reset picker state for this computer
    pickerInput.value = '';
    picker.dataset.selectedId   = '';
    picker.dataset.selectedName = '';
    pickerDrop.style.display = 'none';
    pickerDrop.innerHTML = '';

    fetch('/api/catalog')
        .then(res => res.json())
        .then(catalog => {
            allCatalogItems = catalog;
            renderDropdown(catalog);
        })
        .catch(err => console.error("Error loading catalog for picker:", err));

    // Bind catalog install action button
    const installBtn = document.getElementById('btn-install-catalog-app');
    const newInstallBtn = installBtn.cloneNode(true);
    installBtn.parentNode.replaceChild(newInstallBtn, installBtn);

    newInstallBtn.addEventListener('click', () => {
        const catalogItemId   = picker.dataset.selectedId;
        const selectedName    = picker.dataset.selectedName;
        if (!catalogItemId) {
            showAlert("Please select an application from the catalog first.", "error");
            return;
        }
        if (!confirm(`Are you sure you want to install '${selectedName}' on computer '${comp.name}'? This will copy files and run silent installation remotely.`)) {
            return;
        }
        fetch('/api/deploy', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                computer_name: comp.name,
                catalog_item_id: parseInt(catalogItemId)
            })
        })
        .then(res => res.json())
        .then(res => {
            if (res.success) {
                showAlert(res.message);
                window.location.hash = 'jobs';
                setTimeout(() => selectJob(res.job_id), 500);
            } else {
                showAlert("Deployment failed to initiate: " + res.message, "error");
            }
        })
        .catch(err => {
            console.error("Error deploying patch:", err);
        });
    });


    // Bind Auto-Update Toggle switch
    const toggleInput = document.getElementById('computer-auto-update-toggle');
    toggleInput.checked = comp.auto_update === 1;
    toggleInput.onchange = () => {
        const isChecked = toggleInput.checked ? 1 : 0;
        fetch(`/api/computers/${comp.id}/settings`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ auto_update: isChecked })
        })
        .then(res => res.json())
        .then(res => {
            if (res.success) {
                showAlert(res.message);
                comp.auto_update = isChecked; // Update cached reference
            } else {
                showAlert("Failed to toggle settings: " + res.message, "error");
                toggleInput.checked = !toggleInput.checked; // Revert
            }
        })
        .catch(err => {
            console.error("Error setting auto-update policy:", err);
            toggleInput.checked = !toggleInput.checked;
        });
    };

    const tbody = document.getElementById('table-software-body');
    tbody.innerHTML = '<tr><td colspan="6" class="empty-table-state"><div class="loading-spinner"></div> Loading software list...</td></tr>';

    fetch(`/api/computers/${comp.id}/software`)
        .then(res => res.json())
        .then(software => {
            tbody.innerHTML = '';
            if (software.length === 0) {
                tbody.innerHTML = '<tr><td colspan="6" class="empty-table-state">No software registry information found for this computer. Trigger a scan first.</td></tr>';
                return;
            }

            software.forEach(app => {
                const tr = document.createElement('tr');
                
                const isManaged = app.is_managed === 1 
                    ? '<span class="badge badge-running">Managed</span>' 
                    : '<span class="badge badge-pending">Unmanaged</span>';
                
                let statusBadge = '<span class="badge badge-pending">-</span>';
                let actionBtn = '';
                
                if (app.is_managed === 1) {
                    if (app.status === 'Up-to-date') {
                        statusBadge = '<span class="badge badge-compliant">Up-to-date</span>';
                    } else {
                        statusBadge = '<span class="badge badge-outdated">Outdated</span>';
                        // Fetch catalog item ID to tie to action
                        actionBtn = `<button class="btn btn-primary btn-icon-only" onclick="triggerDeployment('${comp.name}', '${app.name}')" title="Install Latest Version">
                            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="8 17 12 21 16 17"/><line x1="12" y1="12" x2="12" y2="21"/><path d="M20.88 18.09A5 5 0 0 0 18 9h-1.26A8 8 0 1 0 3 16.29"/></svg>
                        </button>`;
                    }
                }

                tr.innerHTML = `
                    <td><strong>${app.name}</strong></td>
                    <td>${app.version}</td>
                    <td>${app.publisher || 'Unknown'}</td>
                    <td>${isManaged}</td>
                    <td>${statusBadge}</td>
                    <td>${actionBtn}</td>
                `;
                tbody.appendChild(tr);
            });
            // Apply current filters (text search and Microsoft filter)
            filterSoftwareTable();
        })
        .catch(err => {
            console.error("Error loading software list:", err);
            tbody.innerHTML = '<tr><td colspan="6" class="empty-table-state">Failed to load software inventory lists.</td></tr>';
        });
}

// --- Software Catalog ---
function loadCatalog() {
    const tbody = document.getElementById('table-catalog-body');
    if (!tbody) return;

    fetch('/api/catalog')
        .then(res => res.json())
        .then(catalog => {
            window.catalogItems = catalog;
            tbody.innerHTML = '';
            if (catalog.length === 0) {
                tbody.innerHTML = '<tr><td colspan="6" class="empty-table-state">Catalog is empty. Add a software definition.</td></tr>';
                return;
            }

            catalog.forEach(item => {
                const tr = document.createElement('tr');
                
                let sourceDisplay = `<code>${item.installer_path}</code>`;
                if (item.install_type === 'URL') {
                    if (item.local_file) {
                        sourceDisplay = `<span class="badge badge-compliant" style="font-size:10px; margin-bottom:4px; display:inline-flex;">Cached</span> <span style="font-size:11px; color:var(--text-secondary);">${item.local_file}</span>`;
                    } else {
                        sourceDisplay = `<span class="badge badge-pending" style="font-size:10px; margin-bottom:4px; display:inline-flex;">Cloud</span> <span style="font-size:11px; color:var(--text-muted); max-width:260px; display:inline-block; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${item.installer_path}">${item.installer_path}</span>`;
                    }
                }

                const downloadBtn = item.install_type === 'URL'
                    ? `<button class="btn btn-secondary btn-icon-only" onclick="downloadCatalogInstaller(${item.id})" title="Cache Installer Locally" style="margin-right: 4px; color: var(--accent-blue); display: inline-flex; vertical-align: middle;">
                           <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
                       </button>`
                    : '';

                tr.innerHTML = `
                    <td><strong>${item.name}</strong></td>
                    <td><code>${item.reg_pattern}</code></td>
                    <td><span class="badge badge-running">${item.latest_version}</span></td>
                    <td>${sourceDisplay}</td>
                    <td><code>${item.silent_args}</code></td>
                    <td style="white-space: nowrap; min-width: 120px; vertical-align: middle;">
                        ${downloadBtn}
                        <button class="btn btn-secondary btn-icon-only" onclick="showCatalogModal(${item.id})" title="Edit Definition" style="margin-right: 4px; display: inline-flex; vertical-align: middle;">
                            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 1 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>
                        </button>
                        <button class="btn btn-secondary btn-icon-only" onclick="deleteCatalogItem(${item.id})" title="Delete Definition" style="color:var(--accent-red); display: inline-flex; vertical-align: middle;">
                            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>
                        </button>
                    </td>
                `;
                tbody.appendChild(tr);
            });
        })
        .catch(err => {
            console.error("Error loading software catalog:", err);
        });
}

function showCatalogModal(itemOrId = null) {
    const modal = document.getElementById('modal-catalog');
    const title = document.getElementById('modal-catalog-title');
    const form = document.getElementById('catalog-form');
    
    form.reset();

    let item = null;
    if (itemOrId) {
        if (typeof itemOrId === 'object') {
            item = itemOrId;
        } else {
            item = (window.catalogItems || []).find(i => i.id === itemOrId);
        }
    }

    if (item) {
        title.textContent = "Edit Software Definition";
        document.getElementById('catalog-item-id').value = item.id;
        document.getElementById('catalog_name').value = item.name;
        document.getElementById('catalog_reg_pattern').value = item.reg_pattern;
        document.getElementById('catalog_winget_id').value = item.winget_id || '';
        document.getElementById('catalog_latest_version').value = item.latest_version;
        document.getElementById('catalog_install_type').value = item.install_type;
        document.getElementById('catalog_installer_path').value = item.installer_path;
        document.getElementById('catalog_silent_args').value = item.silent_args;
        
        // Dispatch change event to set labels correctly
        document.getElementById('catalog_install_type').dispatchEvent(new Event('change'));
    } else {
        title.textContent = "Add Managed Software Definition";
        document.getElementById('catalog-item-id').value = '';
        document.getElementById('catalog_winget_id').value = '';
        document.getElementById('catalog_install_type').value = 'URL';
        document.getElementById('catalog_install_type').dispatchEvent(new Event('change'));
    }

    modal.style.display = 'flex';
}

function closeCatalogModal() {
    document.getElementById('modal-catalog').style.display = 'none';
}

function saveCatalogItem(e) {
    e.preventDefault();

    const id = document.getElementById('catalog-item-id').value;
    const data = {
        name: document.getElementById('catalog_name').value,
        reg_pattern: document.getElementById('catalog_reg_pattern').value,
        winget_id: document.getElementById('catalog_winget_id').value,
        latest_version: document.getElementById('catalog_latest_version').value,
        install_type: document.getElementById('catalog_install_type').value,
        installer_path: document.getElementById('catalog_installer_path').value,
        silent_args: document.getElementById('catalog_silent_args').value
    };

    const url = id ? `/api/catalog/${id}` : '/api/catalog';
    const method = id ? 'PUT' : 'POST';

    fetch(url, {
        method: method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })
    .then(res => res.json())
    .then(res => {
        if (res.success) {
            closeCatalogModal();
            loadCatalog();
            showAlert(res.message);
        } else {
            showAlert("Failed to save catalog definition: " + res.message, "error");
        }
    })
    .catch(err => {
        console.error("Error saving catalog item:", err);
    });
}

function deleteCatalogItem(id) {
    if (!confirm("Are you sure you want to delete this software definition? This will stop compliance monitoring for this application.")) {
        return;
    }

    fetch(`/api/catalog/${id}`, {
        method: 'DELETE'
    })
    .then(res => res.json())
    .then(res => {
        if (res.success) {
            loadCatalog();
            showAlert(res.message);
        } else {
            showAlert("Failed to delete definition: " + res.message, "error");
        }
    })
    .catch(err => {
        console.error("Error deleting catalog item:", err);
    });
}

// Drag and drop local installer uploading
function initUploadDropzone() {
    const dropZone = document.getElementById('drop-zone');
    const fileInput = document.getElementById('file-input');
    const container = document.getElementById('upload-progress-container');
    const fileName = document.getElementById('upload-file-name');
    const fill = document.getElementById('upload-progress-fill');
    const percent = document.getElementById('upload-percent');

    // Click to browse
    dropZone.onclick = () => fileInput.click();

    // Prevent defaults
    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, (e) => {
            e.preventDefault();
            e.stopPropagation();
        }, false);
    });

    // Handle highlight
    ['dragenter', 'dragover'].forEach(eventName => {
        dropZone.addEventListener(eventName, () => {
            dropZone.classList.add('dragover');
        }, false);
    });

    ['dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, () => {
            dropZone.classList.remove('dragover');
        }, false);
    });

    // Handle dropped files
    dropZone.addEventListener('drop', (e) => {
        const dt = e.dataTransfer;
        const files = dt.files;
        if (files.length > 0) {
            uploadFile(files[0]);
        }
    }, false);

    // Handle selected files
    fileInput.onchange = () => {
        if (fileInput.files.length > 0) {
            uploadFile(fileInput.files[0]);
        }
    };

    function uploadFile(file) {
        // Only accept MSI/EXE
        const ext = file.name.split('.').pop().toLowerCase();
        if (ext !== 'msi' && ext !== 'exe') {
            showAlert("Invalid file type. Only Standalone MSI or EXE files are supported.", "error");
            return;
        }

        container.style.display = 'block';
        fileName.textContent = file.name;
        fill.style.width = '0%';
        percent.textContent = '0%';

        const xhr = new XMLHttpRequest();
        const formData = new FormData();
        formData.append('file', file);

        xhr.upload.addEventListener('progress', (e) => {
            if (e.lengthComputable) {
                const pct = Math.round((e.loaded / e.total) * 100);
                fill.style.width = `${pct}%`;
                percent.textContent = `${pct}%`;
            }
        });

        xhr.addEventListener('load', () => {
            if (xhr.status === 200) {
                const res = JSON.parse(xhr.responseText);
                showAlert(res.message);
                // Switch input value in modal easily
                document.getElementById('catalog_installer_path').value = res.filename;
            } else {
                showAlert("File upload failed. Status: " + xhr.status, "error");
            }
        });

        xhr.addEventListener('error', () => {
            showAlert("An error occurred during file upload.", "error");
        });

        xhr.open('POST', '/api/upload-installer');
        xhr.send(formData);
    }
}

// --- Execution logs & Job Console ---
function loadJobs() {
    const tbody = document.getElementById('table-jobs-body');
    if (!tbody) return;

    fetch('/api/jobs')
        .then(res => res.json())
        .then(jobs => {
            tbody.innerHTML = '';
            if (jobs.length === 0) {
                tbody.innerHTML = '<tr><td colspan="5" class="empty-table-state">No execution logs found. Sync or Scan computers first.</td></tr>';
                return;
            }

            jobs.forEach(job => {
                const tr = document.createElement('tr');
                tr.dataset.jobId = job.id;
                
                let badgeClass = 'badge-pending';
                if (job.status === 'Running') badgeClass = 'badge-running';
                else if (job.status === 'Success') badgeClass = 'badge-success';
                else if (job.status === 'Failed') badgeClass = 'badge-failed';

                const targetDisplay = job.target_name.includes(';')
                    ? job.target_name.split(';')[0]
                    : job.target_name;

                tr.innerHTML = `
                    <td>#${job.id}</td>
                    <td><strong>${job.job_type}</strong></td>
                    <td><code>${targetDisplay}</code></td>
                    <td><span class="badge ${badgeClass}">${job.status}</span></td>
                    <td>${new Date(job.start_time).toLocaleString()}</td>
                `;
                
                tr.style.cursor = 'pointer';
                if (selectedJobId === job.id) {
                    tr.classList.add('selected-row-highlight');
                }
                
                tr.addEventListener('click', () => selectJob(job.id));
                tbody.appendChild(tr);
            });
        })
        .catch(err => {
            console.error("Error loading jobs list:", err);
        });
}

function selectJob(jobId) {
    selectedJobId = jobId;
    
    // Highlight selected row in jobs list table
    document.querySelectorAll('#table-jobs-body tr').forEach(row => {
        if (row.dataset.jobId == jobId) {
            row.classList.add('selected-row-highlight');
        } else {
            row.classList.remove('selected-row-highlight');
        }
    });

    // Stop current poller if running
    if (logPollerInterval) {
        clearInterval(logPollerInterval);
        logPollerInterval = null;
    }

    // Load console log details
    const consoleTitle = document.getElementById('console-job-title');
    const consoleSubtitle = document.getElementById('console-job-subtitle');
    const consoleStatus = document.getElementById('console-job-status');
    const terminal = document.getElementById('terminal-stdout');

    terminal.textContent = "Connecting to job log feed...";
    
    function fetchLogDetails() {
        fetch(`/api/jobs/${jobId}`)
            .then(res => res.json())
            .then(job => {
                const targetDisplay = job.target_name.includes(';')
                    ? job.target_name.split(';')[0]
                    : job.target_name;

                consoleTitle.textContent = `${job.job_type}: ${targetDisplay}`;
                consoleSubtitle.textContent = `Started: ${new Date(job.start_time).toLocaleString()}`;
                
                consoleStatus.style.display = 'inline-flex';
                consoleStatus.className = 'badge';
                if (job.status === 'Running') consoleStatus.classList.add('badge-running');
                else if (job.status === 'Success') consoleStatus.classList.add('badge-success');
                else if (job.status === 'Failed') consoleStatus.classList.add('badge-failed');
                consoleStatus.textContent = job.status;

                terminal.textContent = job.logs || "Console initialized. Waiting for execution logs...";
                
                // Auto scroll to bottom
                terminal.scrollTop = terminal.scrollHeight;

                // Stop polling if complete
                if (job.status !== 'Running' && job.status !== 'Pending') {
                    clearInterval(logPollerInterval);
                    logPollerInterval = null;
                    // Reload jobs table to show completed status
                    loadJobs();
                }
            })
            .catch(err => {
                console.error("Error retrieving job log:", err);
                terminal.textContent = "Failed to load log feed details.";
                clearInterval(logPollerInterval);
                logPollerInterval = null;
            });
    }

    fetchLogDetails(); // load once
    
    // Poll logs every 2 seconds for real-time console tailing
    logPollerInterval = setInterval(fetchLogDetails, 2000);
}

// CSS injection for row highlight in jobs list
const style = document.createElement('style');
style.innerHTML = `
    .selected-row-highlight {
        background-color: rgba(0, 242, 254, 0.07) !important;
        border-left: 3px solid var(--accent-blue);
    }
`;
document.head.appendChild(style);

// --- Settings Section ---
function loadSettings() {
    fetch('/api/settings')
        .then(res => res.json())
        .then(settings => {
            document.getElementById('ad_server').value = settings.ad_server || '';
            document.getElementById('ad_domain').value = settings.ad_domain || '';
            document.getElementById('ad_base_dn').value = settings.ad_base_dn || '';
            document.getElementById('ad_user').value = settings.ad_user || '';
            document.getElementById('ad_password').value = settings.ad_password || '';
            document.getElementById('max_concurrent_jobs').value = settings.max_concurrent_jobs || '5';
            document.getElementById('installer_dir').value = settings.installer_dir || '';

            // Proxy settings
            const proxyEnabled = settings.proxy_enabled === '1';
            document.getElementById('proxy_enabled').checked = proxyEnabled;
            document.getElementById('proxy-fields').style.display = proxyEnabled ? 'block' : 'none';
            document.getElementById('proxy_host').value = settings.proxy_host || '';
            document.getElementById('proxy_port').value = settings.proxy_port || '';
            document.getElementById('proxy_user').value = settings.proxy_user || '';
            document.getElementById('proxy_password').value = settings.proxy_password || '';
        })
        .catch(err => {
            console.error("Error loading settings:", err);
        });
}

function saveSettings(e) {
    e.preventDefault();

    const data = {
        ad_server: document.getElementById('ad_server').value,
        ad_domain: document.getElementById('ad_domain').value,
        ad_base_dn: document.getElementById('ad_base_dn').value,
        ad_user: document.getElementById('ad_user').value,
        ad_password: document.getElementById('ad_password').value,
        max_concurrent_jobs: document.getElementById('max_concurrent_jobs').value,
        installer_dir: document.getElementById('installer_dir').value
    };

    fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })
    .then(res => res.json())
    .then(res => {
        if (res.success) {
            showAlert(res.message);
            loadSettings(); // Reload
        } else {
            showAlert("Failed to save configuration settings: " + res.message, "error");
        }
    })
    .catch(err => {
        console.error("Error saving settings:", err);
    });
}

function saveProxySettings() {
    const data = {
        proxy_enabled: document.getElementById('proxy_enabled').checked ? '1' : '0',
        proxy_host: document.getElementById('proxy_host').value,
        proxy_port: document.getElementById('proxy_port').value,
        proxy_user: document.getElementById('proxy_user').value,
        proxy_password: document.getElementById('proxy_password').value
    };

    fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })
    .then(res => res.json())
    .then(res => {
        if (res.success) {
            showAlert('Proxy settings saved successfully.');
            loadSettings();
        } else {
            showAlert('Failed to save proxy settings: ' + res.message, 'error');
        }
    })
    .catch(err => {
        console.error('Error saving proxy settings:', err);
    });
}

// --- Remote Execution / Deployment Triggers ---

function triggerADSync() {
    const btn = document.getElementById('btn-sync-ad-header');
    btn.disabled = true;

    fetch('/api/ad-sync', { method: 'POST' })
        .then(res => res.json())
        .then(res => {
            btn.disabled = false;
            if (res.success) {
                showAlert(res.message);
                // Switch view to jobs
                window.location.hash = 'jobs';
                // Trigger select log once queued
                setTimeout(() => selectJob(res.job_id), 500);
            } else {
                showAlert("Failed to start AD Sync: " + res.message, "error");
            }
        })
        .catch(err => {
            btn.disabled = false;
            console.error("Error triggering AD sync:", err);
        });
}

function triggerSingleScan(computerName) {
    fetch('/api/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            target_type: 'Computer',
            target_name: computerName
        })
    })
    .then(res => res.json())
    .then(res => {
        if (res.success) {
            showAlert(res.message);
            // Switch to jobs log page and track log
            window.location.hash = 'jobs';
            setTimeout(() => selectJob(res.job_ids[0]), 500);
        } else {
            showAlert("Failed to start computer scanning: " + res.message, "error");
        }
    })
    .catch(err => {
        console.error("Error scanning computer:", err);
    });
}

function triggerScan(type, name) {
    fetch('/api/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            target_type: type,
            target_name: name
        })
    })
    .then(res => res.json())
    .then(res => {
        if (res.success) {
            showAlert(res.message);
            window.location.hash = 'jobs';
        } else {
            showAlert("Failed to trigger scans: " + res.message, "error");
        }
    })
    .catch(err => {
        console.error("Error triggering remote scans:", err);
    });
}

function triggerDeployment(computerName, softwareName) {
    // We need to resolve the software catalog ID for the softwareName
    fetch('/api/catalog')
        .then(res => res.json())
        .then(catalog => {
            // Find matched item
            const item = catalog.find(item => item.name === softwareName || new RegExp(item.reg_pattern, 'i').test(softwareName));
            if (!item) {
                showAlert(`Cannot deploy patch: software '${softwareName}' is not defined in the Managed Catalog.`, "error");
                return;
            }

            if (!confirm(`Are you sure you want to deploy the updated patch for '${item.name}' on computer '${computerName}'? This will copy files and run silent installation remotely.`)) {
                return;
            }

            fetch('/api/deploy', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    computer_name: computerName,
                    catalog_item_id: item.id
                })
            })
            .then(res => res.json())
            .then(res => {
                if (res.success) {
                    showAlert(res.message);
                    window.location.hash = 'jobs';
                    setTimeout(() => selectJob(res.job_id), 500);
                } else {
                    showAlert("Deployment failed to initiate: " + res.message, "error");
                }
            })
            .catch(err => {
                console.error("Error deploying patch:", err);
            });
        })
        .catch(err => {
            console.error("Error resolving catalog item:", err);
        });
}

function downloadCatalogInstaller(itemId) {
    fetch(`/api/catalog/${itemId}/download`, { method: 'POST' })
        .then(res => res.json())
        .then(res => {
            if (res.success) {
                showAlert(res.message);
                // Switch view to execution logs
                window.location.hash = 'jobs';
                setTimeout(() => selectJob(res.job_id), 500);
            } else {
                showAlert("Failed to trigger installer download: " + res.message, "error");
            }
        })
        .catch(err => {
            console.error("Error triggering local cache:", err);
        });
}

function triggerCatalogUpdate() {
    const btn = document.getElementById('btn-check-updates');
    btn.disabled = true;

    fetch('/api/catalog/check-updates', { method: 'POST' })
        .then(res => res.json())
        .then(res => {
            btn.disabled = false;
            if (res.success) {
                showAlert(res.message);
                window.location.hash = 'jobs';
                setTimeout(() => selectJob(res.job_id), 500);
            } else {
                showAlert("Failed to start catalog version check: " + res.message, "error");
            }
        })
        .catch(err => {
            btn.disabled = false;
            console.error("Error checking catalog updates:", err);
        });
}

// --- WinGet Package Search and Import Integration ---

let wingetSearchInitialized = false;

function initWinGetSearch() {
    if (wingetSearchInitialized) return;
    
    const searchInput = document.getElementById('search-winget-query');
    const searchBtn = document.getElementById('btn-search-winget');
    
    searchBtn.addEventListener('click', executeWinGetSearch);
    searchInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') {
            executeWinGetSearch();
        }
    });
    
    wingetSearchInitialized = true;
}

function executeWinGetSearch() {
    const query = document.getElementById('search-winget-query').value.trim();
                    
    if (!query) {
        showAlert("Please enter a software name or package ID to search.", "error");
        return;
    }
    
    const tbody = document.getElementById('table-winget-results-body');
    tbody.innerHTML = '<tr><td colspan="5" class="empty-table-state"><div class="loading-spinner"></div> Searching WinGet community library...</td></tr>';
    
    fetch(`/api/catalog/search-winget?q=${encodeURIComponent(query)}`)
        .then(res => res.json())
        .then(packages => {
            tbody.innerHTML = '';
            if (!packages || packages.length === 0 || packages.error) {
                tbody.innerHTML = '<tr><td colspan="5" class="empty-table-state">No matching packages found in the WinGet library. Try a different query.</td></tr>';
                return;
              }
              
              packages.forEach(pkg => {
                  const tr = document.createElement('tr');
                  
                  tr.innerHTML = `
                      <td><code>${pkg.id}</code></td>
                      <td><strong>${pkg.name}</strong></td>
                      <td>${pkg.publisher || '<span style="color:var(--text-muted);">Unknown</span>'}</td>
                      <td><span class="badge badge-running">${pkg.version}</span></td>
                      <td>
                          <button class="btn btn-primary" onclick="importWinGetApp('${pkg.id}', '${pkg.version}')" style="padding: 6px 12px; font-size: 11px; font-weight: 600;">
                              Import Definition
                          </button>
                      </td>
                  `;
                  tbody.appendChild(tr);
              });
          })
          .catch(err => {
              console.error("Error searching WinGet:", err);
              tbody.innerHTML = '<tr><td colspan="5" class="empty-table-state" style="color:var(--accent-red);">Failed to fetch packages from WinGet search API.</td></tr>';
          });
}

function importWinGetApp(packageId, version) {
    showAlert(`Querying installer details for ${packageId} (${version})...`);
    
    fetch(`/api/catalog/winget-details?id=${encodeURIComponent(packageId)}&version=${encodeURIComponent(version)}`)
        .then(res => res.json())
        .then(res => {
            if (res.success) {
                // Open catalog modal and fill values
                const modal = document.getElementById('modal-catalog');
                const title = document.getElementById('modal-catalog-title');
                const form = document.getElementById('catalog-form');
                
                form.reset();
                
                title.textContent = `Import WinGet App: ${res.name}`;
                document.getElementById('catalog-item-id').value = ''; // New item
                document.getElementById('catalog_name').value = res.name;
                document.getElementById('catalog_reg_pattern').value = res.reg_pattern;
                document.getElementById('catalog_winget_id').value = res.id;
                document.getElementById('catalog_latest_version').value = res.version;
                document.getElementById('catalog_install_type').value = 'URL';
                document.getElementById('catalog_installer_path').value = res.installer_url;
                document.getElementById('catalog_silent_args').value = res.silent_args;
                
                // Trigger input change to toggle labels properly
                document.getElementById('catalog_install_type').dispatchEvent(new Event('change'));
                
                // Show the modal
                modal.style.display = 'flex';
                showAlert(`Successfully fetched details for ${res.name}! Verify fields and click Save.`);
            } else {
                showAlert("Failed to retrieve package details: " + res.message, "error");
            }
        })
        .catch(err => {
            console.error("Error importing WinGet package:", err);
            showAlert("Failed to retrieve installer manifest details.", "error");
        });
}
