# Atlas Plugins

Each subdirectory here is one plugin installation containing a `plugin.yaml` manifest
(and, from Phase 2, the plugin's code). The plugin manager scans this directory at startup.

No plugins ship in the foundation phase. Manifest format (validated by
`atlas.plugins.manifest.PluginManifest`):

```yaml
id: com.example.demo          # unique, lowercase, dot/dash/underscore
name: Demo Plugin
version: 1.0.0                # SemVer
entry_point: demo.plugin:DemoPlugin   # imported in Phase 2, ignored today
description: What this plugin does.
permissions: []               # host permissions the plugin will request
capabilities: []              # actions the plugin will expose to the planner
```

Invalid manifests are recorded as FAILED (visible in health/diagnostics) without
affecting other plugins.
