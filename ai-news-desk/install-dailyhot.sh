#!/usr/bin/env bash
# 安装本地热榜服务 DailyHotApi（微博/知乎/抖音/头条），MIT 协议
set -e
cd "$(dirname "$0")"
mkdir -p vendor
if [ ! -d vendor/DailyHotApi ]; then
  git clone --depth 1 https://github.com/imsyy/DailyHotApi.git vendor/DailyHotApi
fi
cd vendor/DailyHotApi
npm install --no-audit --no-fund --ignore-scripts --no-bin-links
node node_modules/typescript/bin/tsc --project tsconfig.json
echo "DailyHotApi installed. collect.py will start it on demand (port 6688)."
