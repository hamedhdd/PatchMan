import re
import logging
from ldap3 import Server, Connection, ALL, NTLM, SIMPLE
from . import db

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("ad_scanner")

def parse_ou_from_dn(dn):
    """
    Parses the direct parent OU or Container from a Distinguished Name.
    e.g., 'CN=PC-01,OU=Sales,DC=domain,DC=local' -> 'OU=Sales,DC=domain,DC=local'
    """
    match = re.search(r',((?:OU|CN)=.*)$', dn, re.IGNORECASE)
    if match:
        # We want the container path, excluding the CN of the computer itself
        parent_dn = match.group(1)
        # If the direct parent is CN=Computers, return that, otherwise OU=...
        return parent_dn
    return "Unknown OU"

def sync_ad():
    """
    Queries Active Directory for all computer accounts and saves/updates them in the local database.
    """
    settings = db.get_settings()
    ad_server = settings.get("ad_server")
    ad_domain = settings.get("ad_domain")
    ad_user = settings.get("ad_user")
    ad_password = settings.get("ad_password")
    base_dn = settings.get("ad_base_dn")

    if not ad_server or not base_dn:
        logger.error("AD Server or Base DN is not configured in settings.")
        return False, "AD Server or Base DN not configured."

    logger.info(f"Connecting to Active Directory LDAP server: {ad_server}...")
    
    try:
        # Initialize LDAP Server
        server = Server(ad_server, get_info=ALL)
        
        # Decide authentication mechanism
        if ad_user and ad_password:
            # Check if username contains domain
            if "\\" not in ad_user and "@" not in ad_user and ad_domain:
                user_dn = f"{ad_domain}\\{ad_user}"
            else:
                user_dn = ad_user
            
            logger.info(f"Authenticating as user: {user_dn}")
            # Use NTLM or SIMPLE based on input format
            if "\\" in user_dn:
                conn = Connection(server, user=user_dn, password=ad_password, authentication=NTLM)
            else:
                conn = Connection(server, user=user_dn, password=ad_password, authentication=SIMPLE)
        else:
            logger.info("Connecting with anonymous / default credentials...")
            conn = Connection(server)

        if not conn.bind():
            logger.error(f"Failed to bind to LDAP server: {conn.result}")
            return False, f"LDAP Bind Failed: {conn.result.get('description', 'Unknown error')}"

        logger.info("LDAP Bind successful. Searching for computers...")

        # Search for computer objects
        # Filters: (objectCategory=computer) and computer is enabled (not userAccountControl:1.2.840.113556.1.4.803:=2)
        search_filter = "(&(objectCategory=computer)(!(userAccountControl:1.2.840.113556.1.4.803:=2)))"
        
        conn.search(
            search_base=base_dn,
            search_filter=search_filter,
            attributes=["sAMAccountName", "distinguishedName", "operatingSystem", "operatingSystemVersion", "userAccountControl"]
        )

        logger.info(f"Found {len(conn.entries)} computer objects in AD.")
        
        count = 0
        for entry in conn.entries:
            dn = entry.distinguishedName.value
            sam_name = entry.sAMAccountName.value
            
            # Clean computer name (remove trailing $)
            computer_name = sam_name.rstrip('$')
            
            # Extract OU path
            ou = parse_ou_from_dn(dn)
            
            # Extract Operating System info
            os_name = entry.operatingSystem.value if hasattr(entry, "operatingSystem") and entry.operatingSystem else "Unknown OS"
            if hasattr(entry, "operatingSystemVersion") and entry.operatingSystemVersion:
                os_name = f"{os_name} ({entry.operatingSystemVersion.value})"

            # Save/Update in database
            db.add_computer(computer_name, dn, ou, os_name)
            count += 1

        conn.unbind()
        logger.info(f"Successfully synchronized {count} computer accounts from Active Directory.")
        return True, f"Successfully synced {count} computers."

    except Exception as e:
        logger.exception("An error occurred during AD synchronization:")
        return False, str(e)

if __name__ == "__main__":
    db.init_db()
    success, message = sync_ad()
    print(f"AD Sync Result: Success={success}, Message={message}")
