# 内容采集器

这是 LearnAssistant 项目内的通用内容采集模块，页面包含设备连接、采集任务和采集数据清单，不绑定具体行业方向。

## 启动工作台

需要 Node.js 22.13 或更新版本，以及 Python 3。

```bash
cd content-collector
node server.mjs
```

浏览器打开 `http://127.0.0.1:8793`。

## 连接 Android 手机

手机打开开发者选项和 USB 调试，在手机上确认 Mac 的授权。

首次使用时，在网页点“创建设备凭据”，下载节点配置到项目的 `.local/android-node.json`。也可以执行：

```bash
node scripts/create-node-token.mjs --name 采集手机 --output .local/android-node.json
python3 -m pip install -r phone/requirements.txt
adb devices -l
python3 scripts/local_android.py --serial auto --token-file .local/android-node.json --auto-start
```

auto 要求电脑上只有一台已授权的 Android 手机。可以先启动后台连接，再插入手机。USB 中断后节点会等待手机重新出现。去掉 `--auto-start` 后，可以在网页中手动点击“开始”。

## 数据处理

任务页支持按关键词或博主创建任务，按平台拆分任务。数据清单支持搜索、平台筛选、分页和单条删除。任务页支持删除任务及其全部数据，也支持重试已停止或受阻的任务。

采集数据库位于 `.local/collector.sqlite`。手机节点凭据、运行日志、屏幕截图和临时证据保留在本机，不进入 Git 提交。
