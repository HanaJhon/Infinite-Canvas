# Local Vendor Assets

This folder contains third-party assets mirrored locally so the app can load without CDN access.

## JavaScript

- `js/tailwindcss-cdn.js`: local mirror of `https://cdn.tailwindcss.com`
- `js/lucide.js`: local mirror of `https://unpkg.com/lucide@latest`
- `js/three-0.160.0.module.js`: local mirror of `https://unpkg.com/three@0.160.0/build/three.module.js`
- `js/three-gltf-loader.module.js`: local mirror of `https://unpkg.com/three@0.160.0/examples/jsm/loaders/GLTFLoader.js`（混元3D 节点的 GLB 加载；import 路径已改写为相对 `./three-0.160.0.module.js`，**必须从 `static/vendor/js/` 同目录解析**）
- `js/three-buffer-geometry-utils.module.js`: local mirror of `https://unpkg.com/three@0.160.0/examples/jsm/utils/BufferGeometryUtils.js`（GLTFLoader 的唯一依赖，同上）
  - 2026-12-14：`js/photopea.min.js` 与 `static/photopea-viewer.html` 已随「在线 PS」入口一起删除 ——
    拆分图层的精细编辑改成自研画板，不再嵌入外部编辑器。缺文件是本意，别从 CDN 补回来。

## CSS

- `css/fonts.css`: local `@font-face` declarations used by all pages.

## Fonts

- `fonts/inter-5.ttf`: Inter 300
- `fonts/inter-4.ttf`: Inter 400
- `fonts/inter-3.ttf`: Inter 500
- `fonts/inter-2.ttf`: Inter 600
- `fonts/inter-1.ttf`: Inter 800
- `fonts/jetbrains-mono-7.ttf`: JetBrains Mono 400
- `fonts/jetbrains-mono-6.ttf`: JetBrains Mono 700
- `fonts/space-grotesk-9.ttf`: Space Grotesk 300
- `fonts/space-grotesk-10.ttf`: Space Grotesk 500
- `fonts/space-grotesk-8.ttf`: Space Grotesk 700
