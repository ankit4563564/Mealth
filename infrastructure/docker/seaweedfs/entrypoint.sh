#!/bin/sh
# Starts a single-node SeaweedFS (master + volume + filer + S3 gateway) with one
# identity whose credentials come from the environment. No anonymous identity is
# configured, so every request must be signed: buckets are private.
set -eu

: "${S3_ACCESS_KEY_ID:?S3_ACCESS_KEY_ID is required}"
: "${S3_SECRET_ACCESS_KEY:?S3_SECRET_ACCESS_KEY is required}"

config_dir=/tmp/seaweedfs
mkdir -p "$config_dir"
umask 077
cat > "$config_dir/s3.json" <<JSON
{
  "identities": [
    {
      "name": "mealth-api",
      "credentials": [
        {"accessKey": "${S3_ACCESS_KEY_ID}", "secretKey": "${S3_SECRET_ACCESS_KEY}"}
      ],
      "actions": ["Admin", "Read", "List", "Tagging", "Write"]
    }
  ]
}
JSON

exec weed server \
  -dir=/data \
  -ip=0.0.0.0 \
  -ip.bind=0.0.0.0 \
  -volume.max=0 \
  -master.volumeSizeLimitMB=1024 \
  -filer \
  -s3 \
  -s3.port=8333 \
  -s3.config="$config_dir/s3.json"
