# Security notes

The phone remote is a convenience for your own home network. It is not hardened for the open internet and you should not put it there.

## Recommendations
- **Home network only.** Do not forward a router port to the Pi and do not publish it through a tunnel or a cloud service. If the phone page can be reached from outside your home, treat that as a mistake and fix it.
- **Use a strong PIN.** Pick a long one (8 digits or more). The PIN is stored as a salted hash, wrong guesses are rate-limited, and a successful login sets a long-lived cookie on that phone, so log in only on phones you own.
- **Separate network.** If your router supports it, put the Pi on a guest or IoT network and allow your phone to reach only the remote page.
- **Keep the Pi updated** (`sudo apt update && sudo apt full-upgrade`), change the default password of the `pi` user, and use SSH keys instead of passwords.
- **One-time code (optional).** The login page can send a 6-digit code to a Telegram bot you create (`~/telegram.conf`, mode 600), valid 10 minutes, limited tries. This is off unless you configure it. Keep the bot token private. You could adapt the same idea to SMS or email.
- **Photos stay local.** The frame plays files stored on the Pi. It does not upload anything. Keep the Pi's SD card and your backups in mind if the photos are private.
- **Secrets are not in this repository.** `remote.conf` (PIN hash), `telegram.conf` and certificates are per-install files and are in `.gitignore`. Never commit them.

## Reporting a problem
Open an issue on the repository without including secrets or your network details.
