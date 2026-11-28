#!/bin/sh
# Pick the DNS provider from the domain: *.duckdns.org -> duckdns, anything else -> cloudflare.
set -eu
case "$HTTPS_DOMAIN" in
  *.duckdns.org) DNS_PROVIDER=duckdns ;;
  *) DNS_PROVIDER=cloudflare ;;
esac
export DNS_PROVIDER
echo "LAN_Downloader HTTPS: ${HTTPS_DOMAIN} via ${DNS_PROVIDER} DNS challenge"
exec caddy run --config /etc/caddy/Caddyfile --adapter caddyfile
