# Knowledge Spaces

每个子目录对应一个 `kb_space.slug`：

```text
knowledge/
  data-platform/
    source/        # 人工维护的知识源（数据字典/指标/SOP）
    openwiki/      # OpenWiki 生成产物，发布 API 读取这里
```

## 规则

- `source/` 是唯一事实来源，`openwiki/` 是构建产物；
- 发布前由 CI 运行 OpenWiki 并校验；
- 不要把密钥、个人隐私、未脱敏数据写入任何文件；
- 空间目录名必须与 `kb_space.slug` 一致；
- 后端只读 `KNOWLEDGE_WIKI_ROOT/<space_slug>`。

## 本地生成

```bash
cd knowledge/data-platform
npx -y openwiki@0.7.2 code --update --print --language zh-CN
```

需要 Node.js 22.22 与 `OPENWIKI_PROVIDER` / `OPENAI_COMPATIBLE_*` 凭据。

## 本地发布

```bash
curl -X POST \
  -H "X-Publish-Token: $KNOWLEDGE_PUBLISH_TOKEN" \
  -F "version=20261102-1" \
  -F "commit_sha=$(git rev-parse --short HEAD)" \
  -F "archive=@data-platform-openwiki.zip" \
  http://127.0.0.1:8001/api/v1/knowledge/spaces/by-slug/data-platform/publish-wiki/archive
```
