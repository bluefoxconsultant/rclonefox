// SPDX-License-Identifier: GPL-3.0-or-later
// Test helper: loads both plugins the way KIO does and prints what they answer for the given paths.
#include <KAbstractFileItemActionPlugin>
#include <KFileItem>
#include <KFileItemListProperties>
#include <KOverlayIconPlugin>
#include <KPluginFactory>
#include <KPluginMetaData>
#include <QAction>
#include <QApplication>
#include <QMenu>
#include <QPluginLoader>
#include <QTextStream>
#include <QUrl>

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    QTextStream out(stdout);
    KOverlayIconPlugin *overlay = nullptr;
    const auto overlays = KPluginMetaData::findPlugins(QStringLiteral("kf6/overlayicon"), {}, KPluginMetaData::AllowEmptyMetaData);
    for (const KPluginMetaData &data : overlays) {
        if (data.fileName().contains(QLatin1String("rclonefox"))) {
            overlay = qobject_cast<KOverlayIconPlugin *>(QPluginLoader(data.fileName()).instance());
        }
    }
    KAbstractFileItemActionPlugin *menu = nullptr;
    const auto menus = KPluginMetaData::findPlugins(QStringLiteral("kf6/kfileitemaction"));
    for (const KPluginMetaData &data : menus) {
        if (data.pluginId().contains(QLatin1String("rclonefox"))) {
            menu = KPluginFactory::instantiatePlugin<KAbstractFileItemActionPlugin>(data, &app).plugin;
        }
    }
    out << "status icons plugin: " << (overlay ? "loaded" : "NOT loaded") << "\n";
    out << "menu plugin: " << (menu ? "loaded" : "NOT loaded") << "\n";
    const QStringList args = app.arguments().mid(1);
    for (const QString &a : args) {
        const QUrl url = QUrl::fromLocalFile(a);
        QString line = overlay ? overlay->getOverlays(url).join(QLatin1Char(',')) : QString();
        if (menu) {
            const QList<QAction *> acts = menu->actions(KFileItemListProperties(KFileItemList{KFileItem(url)}), nullptr);
            line += QStringLiteral("\tmenu: ");
            if (acts.isEmpty()) {
                line += QStringLiteral("hidden");
            } else {
                line += QStringLiteral("%1 entries, icon %2").arg(acts.first()->menu()->actions().size()).arg(acts.first()->icon().isNull() ? QStringLiteral("MISSING") : QStringLiteral("ok"));
            }
        }
        out << line << "\t" << a << "\n";
    }
    return (overlay && menu) ? 0 : 1;
}
