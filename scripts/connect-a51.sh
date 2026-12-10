#!/usr/bin/env bash
set -Eeuo pipefail
if [[ $EUID -ne 0 ]]; then exec sudo bash "$0" "$@"; fi
find_iface() { for p in /sys/class/net/*; do if [[ $(cat "$p/address") == 02:a5:10:00:00:02 ]]; then basename "$p"; return; fi; done; return 1; }
wait_iface() { local i; for ((i=0;i<30;i++)); do if find_iface; then return; fi; sleep 1; done; return 1; }
IFACE=$(wait_iface) || { echo 'Attach A51 USB gadget via usbipd first'; exit 1; }
DRIVER=/sys/bus/usb/drivers/cdc_ether
USB_IF=$(basename "$(readlink -f "/sys/class/net/$IFACE/device")")
[[ -e $DRIVER/$USB_IF ]] || { echo 'Not bound to cdc_ether'; exit 1; }
ip link set "$IFACE" down
printf '%s\n' "$USB_IF" > "$DRIVER/unbind"
sleep 2
printf '%s\n' "$USB_IF" > "$DRIVER/bind"
sleep 2
IFACE=$(wait_iface)
ip link set "$IFACE" up
ip addr replace 172.16.42.2/24 dev "$IFACE"
ip neigh flush dev "$IFACE"
ping -c 5 -W 2 172.16.42.1
