# Paste into `fusion_execute` to list every hub and project you can see, so you can pick
# HUB_FILTER / PROJECT_FILTER values before exporting. Fast: it does not walk folders or files.
hubs = app.data.dataHubs
original = app.data.activeHub
for i in range(hubs.count):
    hub = hubs.item(i)
    app.data.activeHub = hub
    projects = hub.dataProjects
    print("HUB: %s  (%d projects)" % (hub.name, projects.count))
    for j in range(projects.count):
        print("   - " + projects.item(j).name)
if original:
    app.data.activeHub = original
