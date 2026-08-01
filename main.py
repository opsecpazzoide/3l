import json
import os
import random
import string
import sys
import threading
import time
from queue import Queue
fromைimport requests
from colorama import Fore, Style, init

# Initialize colorama
init(autoreset=True)

# -----------------------------------------------------------------------------
# Configuration & Setup Files Creation (if missing)
# -----------------------------------------------------------------------------
def initialize_files():
    if not os.path.exists("config.json"):
        default_config = {
            "webhook_url": "YOUR_DISCORD_WEBHOOK_URL_HERE",
            "concurrency": 5,
            "timeout": 10,
            "max_retries": 3
        }
        with open("config.json", "w") as f:
            json.dump(default_config, f, indent=4)
        print(f"{Fore.YELLOW}[INFO] Created default 'config.json'. Please configure your webhook URL.{Style.RESET_ALL}")

    if not os.path.exists("proxy.txt"):
        with open("proxy.txt", "w") as f:
            f.write("# Format: user:pass@host:port or host:port\n")
        print(f"{Fore.YELLOW}[INFO] Created empty 'proxy.txt'. Add your proxies before running proxy-dependent checks.{Style.RESET_ALL}")

    if not os.path.exists("list.txt"):
        with open("list.txt", "w") as f:
            f.write("example_user_1\nexample_user_2\n")
        print(f"{Fore.YELLOW}[INFO] Created sample 'list.txt'.{Style.RESET_ALL}")

initialize_files()

# Load Configuration
try:
    with open("config.json", "r") as f:
        config = json.load(f)
except Exception as e:
    print(f"{Fore.RED}[ERROR] Failed to load config.json: {e}{Style.RESET_ALL}")
    sys.exit(1)

WEBHOOK_URL = config.get("webhook_url", "")
CONCURRENCY = config.get("concurrency", 5)
TIMEOUT = config.get("timeout", 10)
MAX_RETRIES = config.get("max_retries", 3)


# -----------------------------------------------------------------------------
# Proxy Manager
# -----------------------------------------------------------------------------
class ProxyManager:
    def __init__(self, filepath="proxy.txt"):
        self.proxies = []
        self.lock = threading.Lock()
        self.load_proxies(filepath)

    def load_proxies(self, filepath):
        if not os.path.exists(filepath):
            return
        with open(filepath, "r") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                # Format expected: user:pass@host:port or host:port
                proxy_str = line
                if "://" not in proxy_str:
                    proxy_formatted = f"http://{proxy_str}"
                else:
                    proxy_formatted = proxy_str
                self.proxies.append(proxy_formatted)
        
        if self.proxies:
            print(f"{Fore.GREEN}[PROXY] Loaded {len(self.proxies)} proxies successfully.{Style.RESET_ALL}")
        else:
            print(f"{Fore.YELLOW}[PROXY] No proxies loaded. Running locally (unproxied).{Style.RESET_ALL}")

    def get_proxy(self):
        with self.lock:
            if not self.proxies:
                return None
            proxy = random.choice(self.proxies)
            return {
                "http": proxy,
                "https": proxy
            }


# -----------------------------------------------------------------------------
# Webhook Notifier
# -----------------------------------------------------------------------------
def send_webhook(username):
    if not WEBHOOK_URL or "YOUR_DISCORD_WEBHOOK_URL" in WEBHOOK_URL:
        return
    
    payload = {
        "content": None,
        "embeds": [
            {
                "title": "🎉 Available Discord Username Found!",
                "description": f"The username **`{username}`** is available!",
                "color": 65280,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            }
        ]
    }
    try:
        requests.post(WEBHOOK_URL, json=payload, timeout=5)
    except Exception as e:
        print(f"{Fore.RED}[WEBHOOK ERROR] Failed to send notification: {e}{Style.RESET_ALL}")


# -----------------------------------------------------------------------------
# Username Checker
# -----------------------------------------------------------------------------
def check_username(username, proxy_manager):
    # Discord API endpoint for checking username availability (modern system)
    url = f"https://discord.com/api/v9/users/@me/pomelo-attempt"
    
    headers = {
        "Authorization": "YOUR_USER_OR_BOT_TOKEN", # Needs valid auth for strict checking, or handle guest flows if applicable
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    
    payload = {"username": username}

    retries = 0
    while retries < MAX_RETRIES:
        proxies = proxy_manager.get_proxy()
        try:
            # Note: Checking pomelo-attempt usually requires a valid user token header.
            # If unauthenticated, Discord may return 401 Unauthorized.
            response = requests.post(url, json=payload, headers=headers, proxies=proxies, timeout=TIMEOUT)
            
            if response.status_code == 200:
                data = response.json()
                if data.get("taken") is False:
                    print(f"{Fore.GREEN}[AVAILABLE] {username}{Style.RESET_ALL}")
                    send_webhook(username)
                    return "available"
                else:
                    print(f"{Fore.RED}[TAKEN] {username}{Style.RESET_ALL}")
                    return "taken"
            
            elif response.status_code == 429:
                retry_after = response.json().get("retry_after", 5)
                print(f"{Fore.YELLOW}[RATE-LIMITED] Backing off for {retry_after}s...{Style.RESET_ALL}")
                time.sleep(retry_after)
                retries += 1
                continue
                
            elif response.status_code == 401:
                print(f"{Fore.RED}[AUTH ERROR] Invalid token or unauthorized request. Update headers with a valid token.{Style.RESET_ALL}")
                return "error"
                
            else:
                print(f"{Fore.YELLOW}[HTTP {response.status_code}] Username: {username}{Style.RESET_ALL}")
                return "error"

        except requests.exceptions.RequestException as e:
            retries += 1
            time.sleep(1)
            
    print(f"{Fore.RED}[ERROR] Max retries reached for username: {username}{Style.RESET_ALL}")
    return "error"


# -----------------------------------------------------------------------------
# Username Generators
# -----------------------------------------------------------------------------
def generate_random_chars(length):
    # Discord allows letters, numbers, periods, and underscores
    chars = string.ascii_lowercase + string.digits + "_."
    while True:
        # Avoid starting or ending with a period, or double periods
        name = "".join(random.choices(chars, k=length))
        if name.startswith(".") or name.endswith(".") or ".." in name:
            continue
        yield name

def generate_letters_only(length):
    chars = string.ascii_lowercase
    while True:
        yield "".join(random.choices(chars, k=length))


# -----------------------------------------------------------------------------
# Worker Thread / Concurrency Controller
# -----------------------------------------------------------------------------
def worker(queue, proxy_manager):
    while not queue.empty():
        username = queue.get()
        try:
            check_username(username, proxy_manager)
        except Exception as e:
            print(f"{Fore.RED}[THREAD ERROR] {e}{Style.RESET_ALL}")
        finally:
            queue.task_done()


# -----------------------------------------------------------------------------
# Main Menu & Execution Flow
# -----------------------------------------------------------------------------
def main():
    proxy_manager = ProxyManager()

    while True:
        print(f"\n{Style.BRIGHT}{Fore.CYAN}=== Discord Username Checker ==={Style.RESET_ALL}")
        print(f"{Fore.CYAN}[1]{Style.RESET_ALL} Load usernames from list.txt")
        print(f"{Fore.CYAN}[2]{Style.RESET_ALL} Generate & check random 4-character usernames (mixed)")
        print(f"{Fore.CYAN}[3]{Style.RESET_ALL} Generate & check random 4-letter-only usernames (a-z)")
        print(f"{Fore.CYAN}[4]{Style.RESET_ALL} Generate & check random 3-character usernames (mixed)")
        print(f"{Fore.CYAN}[5]{Style.RESET_ALL} Exit")
        
        choice = input(f"\n{Fore.GREEN}Select an option (1-5): {Style.RESET_ALL}").strip()

        usernames_to_check = []

        if choice == "1":
            if not os.path.exists("list.txt"):
                print(f"{Fore.RED}[ERROR] list.txt not found.{Style.RESET_ALL}")
                continue
            with open("list.txt", "r") as f:
                usernames_to_check = [line.strip() for line in f if line.strip()]
            print(f"{Fore.GREEN}[INFO] Loaded {len(usernames_to_check)} usernames from list.txt.{Style.RESET_ALL}")

        elif choice == "2":
            try:
                count = int(input(f"{Fore.GREEN}How many 4-char usernames to generate? : {Style.RESET_ALL}"))
            except ValueError:
                continue
            gen = generate_random_chars(4)
            usernames_to_check = [next(gen) for _ in range(count)]

        elif choice == "3":
            try:
                count = int(input(f"{Fore.GREEN}How many 4-letter-only usernames to generate? : {Style.RESET_ALL}"))
            except ValueError:
                continue
            gen = generate_letters_only(4)
            usernames_to_check = [next(gen) for _ in range(count)]

        elif choice == "4":
            try:
                count = int(input(f"{Fore.GREEN}How many 3-char usernames to generate? : {Style.RESET_ALL}"))
            except ValueError:
                continue
            gen = generate_random_chars(3)
            usernames_to_check = [next(gen) for _ in range(count)]

        elif choice == "5":
            print(f"{Fore.CYAN}Exiting... Goodbye!{Style.RESET_ALL}")
            sys.exit(0)
        else:
            print(f"{Fore.RED}[ERROR] Invalid option selected.{Style.RESET_ALL}")
            continue

        if not usernames_to_check:
            print(f"{Fore.YELLOW}[INFO] No usernames to check.{Style.RESET_ALL}")
            continue

        # Setup Queue and Threads
        queue = Queue()
        for u in usernames_to_check:
            queue.put(u)

        print(f"{Fore.CYAN}[INFO] Starting checks using {CONCURRENCY} threads...{Style.RESET_ALL}")
        
        threads = []
        try:
            for _ in range(min(CONCURRENCY, len(usernames_to_check))):
                t = threading.Thread(target=worker, args=(queue, proxy_manager))
                t.daemon = True
                t.start()
                threads.append(t)

            queue.join()
        except KeyboardInterrupt:
            print(f"\n{Fore.YELLOW}[INFO] Interrupted by user. Cleaning up...{Style.RESET_ALL}")
            break

        print(f"{Fore.GREEN}[INFO] Batch processing complete.{Style.RESET_ALL}")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(f"\n{Fore.CYAN}Exiting program safely.{Style.RESET_ALL}")
        sys.exit(0)
