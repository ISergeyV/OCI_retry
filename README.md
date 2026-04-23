# OCI Resource Manager Autoretry Script

This script is designed to automatically retry resource creation in Oracle Cloud Infrastructure (OCI) via Resource Manager. It is specifically optimized for "catching" Always Free resources (such as Ampere A1 ARM instances) when they are temporarily unavailable in a region ("Out of host capacity").

## Features

*   **Auto-Retry Loop:** The script creates Apply Jobs for your stack repeatedly until resources are successfully allocated.
*   **Smart Error Analysis:** It parses full Terraform execution logs. If it detects a capacity-related error, it continues the loop. If a critical configuration error occurs, it stops and notifies you.
*   **Email Notifications:** Receive an email immediately upon successful instance creation or if a fatal error occurs.
*   **API Rate Limit Handling:** Automatically handles `TooManyRequests` (429) errors and OCI API timeouts.
*   **Security:** All sensitive information (passwords, OCIDs) is stored in a separate `.env` file, which is excluded from the repository.

## Prerequisites

1.  **OCI CLI:** You must have the [OCI CLI](https://docs.oracle.com/en-us/iaas/Content/API/SDKDocs/cliinstall.htm) installed and configured. Verify it with `oci iam user get --user-id <your_ocid>`.
2.  **OCI Stack:** You need a pre-configured Stack in Resource Manager that you wish to execute.
3.  **Gmail App Password:** If using Gmail for notifications, generate an [App Password](https://support.google.com/accounts/answer/185833).

## Installation

1. Clone the repository:
   ```bash
   git clone <your_repository_url>
   cd OCI_retry
   ```

2. Create a virtual environment and install dependencies:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Create your `.env` file from the template:
   ```bash
   cp .env.example .env
   ```

## Configuration (.env)

Edit the `.env` file and fill in the following fields:

*   `STACK_ID`: The OCID of your Stack in Oracle Cloud.
*   `EMAIL_FROM`: Your Gmail address (sender).
*   `EMAIL_TO`: The address where you want to receive notifications.
*   `EMAIL_APP_PWD`: Your 16-character Gmail App Password.

## Usage

### Run in Foreground (Testing):
```bash
python3 oci_retry.py
```

### Run in Background (Recommended):
To keep the script running after closing the terminal, use `nohup`:
```bash
nohup python3 oci_retry.py > retry.log 2>&1 &
```

*   **Monitor logs:** `tail -f retry.log`
*   **Stop script:** `pkill -f oci_retry.py`

## License

MIT
