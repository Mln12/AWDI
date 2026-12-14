# AWDI (Automatic WiFi Driver Installer)

A Windows utility designed to automate the detection and installation of missing or broken Wi-Fi drivers.

## Overview

Setting up a fresh Windows installation or troubleshooting network adapter issues often hits a catch-22: you need an internet connection to download Wi-Fi drivers, and you need Wi-Fi drivers to get online. AWDI resolves this by automatically identifying your wireless network adapter and installing the appropriate drivers without manual Device Manager searches.

## Prerequisites

* **Operating System:** Windows 10 or Windows 11
* **Privileges:** Administrator rights (required for driver installation)

## Usage

1. Download the latest release from the [Releases](https://github.com) page (or clone this repository).
2. Right-click the executable/script and select **Run as administrator**.
3. Follow the on-screen prompts to detect your hardware and install the driver.
4. Restart your computer if prompted to complete the setup.

## Troubleshooting

* **Permission Denied:** Ensure the tool is launched with elevated (Administrator) privileges.
* **Driver Not Found:** If your specific network card is not recognized automatically, check Device Manager under **Network adapters** for the Hardware ID (`VEN_XXXX&DEV_XXXX`) and open an issue in this repository.

## Contributing

Contributions, bug reports, and feature requests are welcome. Feel free to open an [issue](https://github.com) or submit a pull request.

## License

This project is open-source. Specify your license here (e.g., MIT, GPL-3.0).
