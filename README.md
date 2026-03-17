# Sandbox CLI

一个用于在当前或指定目录内管理 sandbox 文件的命令行工具，支持 link/copy 两种模式。

## 安装（方案 B：本地开发模式）



创建虚拟环境：

```bash
python -m venv .venv
```

激活虚拟环境：

```bash
source .venv/bin/activate
```

在项目根目录执行：

```bash
python -m pip install -e .
```

安装完成后，任意目录可直接使用：

```bash
sandbox --help
```

## 快速开始

初始化 sandbox（在当前目录）：

```bash
sandbox init
```

或在指定目录初始化：

```bash
sandbox init --path /path/to/dir
```

## 常用命令

添加文件（link/copy）：

```bash
sandbox add --mode link /abs/path/to/file --dest relative/path/in/sandbox
sandbox add --mode copy /abs/path/to/file --dest relative/path/in/sandbox
```

如果不传 `--dest`，默认使用源文件名。

查看已登记文件：

```bash
sandbox list
```

同步副本（copy 模式）：

```bash
sandbox sync --to-source
sandbox sync --from-source
```

仅同步单个文件：

```bash
sandbox sync --to-source --path relative/path/in/sandbox
```

把 sandbox 内新文件登记为 link/copy：

```bash
sandbox move --from-sandbox relative/path/in/sandbox --mode link --to /abs/path/to/target
sandbox move --from-sandbox relative/path/in/sandbox --mode copy --to /abs/path/to/target
```

移除登记并删除 sandbox 内文件：

```bash
sandbox remove relative/path/in/sandbox
```

## 目录结构

初始化后，sandbox 根目录下会包含：

- `.meta/index.json`：索引与状态信息
- `.meta/config.json`：默认模式配置

## 注意事项

- link 模式：sandbox 内文件是源文件链接，修改即生效。
- copy 模式：sandbox 内是副本，需要 `sync` 才会回写到源文件。
