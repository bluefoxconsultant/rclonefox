// SPDX-License-Identifier: GPL-3.0-or-later
// The rclonefox submenu in Dolphin's right-click menu.
// It only appears when every selected item is inside an rclone mount known to rclonefox.

#include <KAbstractFileItemActionPlugin>
#include <KFileItemListProperties>
#include <KPluginFactory>

#include <QAction>
#include <QDir>
#include <QFile>
#include <QIcon>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMenu>
#include <QProcess>
#include <QSet>
#include <QStandardPaths>

class RclonefoxMenu : public KAbstractFileItemActionPlugin
{
    Q_OBJECT

public:
    explicit RclonefoxMenu(QObject *parent, const QVariantList & = {})
        : KAbstractFileItemActionPlugin(parent)
    {
    }

    QList<QAction *> actions(const KFileItemListProperties &props, QWidget *parent) override
    {
        bool allNextcloud = true;
        const QStringList roots = mountRoots();
        if (roots.isEmpty() || props.urlList().isEmpty()) {
            return {};
        }
        QStringList paths;
        const QList<QUrl> urls = props.urlList();
        for (const QUrl &url : urls) {
            if (!url.isLocalFile()) {
                return {};
            }
            const QString path = QDir::cleanPath(url.toLocalFile());
            bool inside = false;
            for (const QString &root : roots) {
                if (path == root || path.startsWith(root + QLatin1Char('/'))) {
                    inside = true;
                    allNextcloud = allNextcloud && m_nextcloud.contains(root);
                    break;
                }
            }
            if (!inside) {
                return {};
            }
            paths.append(path);
        }

        QString program = QStandardPaths::findExecutable(QStringLiteral("rclonefox"));
        if (program.isEmpty()) {
            program = QDir::homePath() + QStringLiteral("/.local/bin/rclonefox");
        }
        QIcon icon = QIcon::fromTheme(QStringLiteral("rclonefox"));
        if (icon.isNull()) {
            icon = QIcon(QStandardPaths::locate(QStandardPaths::GenericDataLocation,
                                                QStringLiteral("icons/hicolor/scalable/apps/rclonefox.svg")));
        }

        auto *menu = new QMenu(parent);
        struct Entry {
            const char *action;
            const char *label;
            const char *icon;
        };
        static const Entry entries[] = {
            {"keep", "Always keep on this device", "cloud-download"},
            {"free", "Free up space", "edit-clear-all"},
            {nullptr, nullptr, nullptr},
            {"first", "Upload first", "go-top"},
            {"back", "Upload last", "go-bottom"},
            {"hold", "Hold upload", "media-playback-pause"},
            {"release", "Release upload", "media-playback-start"},
            {nullptr, nullptr, nullptr},
            {"always-first", "Always upload this first", "favorite"},
            {"always-hold", "Always hold this", "dialog-cancel"},
            {"forget", "Forget rule for this", "edit-clear"},
        };
        for (const Entry &e : entries) {
            if (!e.action) {
                menu->addSeparator();
                continue;
            }
            QAction *act = menu->addAction(QIcon::fromTheme(QLatin1String(e.icon)), label(e.action, QString::fromUtf8(e.label)));
            const QStringList args = QStringList{QString::fromLatin1(e.action)} + paths;
            connect(act, &QAction::triggered, this, [program, args]() {
                QProcess::startDetached(program, args);
            });
        }
        if (allNextcloud && paths.size() == 1) {
            menu->addSeparator();
            QAction *act = menu->addAction(QIcon::fromTheme(QStringLiteral("document-share")), label("share", QStringLiteral("Create public link…")));
            const QStringList args{QStringLiteral("share"), paths.first()};
            connect(act, &QAction::triggered, this, [program, args]() {
                QProcess::startDetached(program, args);
            });
        }
        auto *top = new QAction(icon, QStringLiteral("rclonefox"), parent);
        top->setMenu(menu);
        return {top};
    }

private:
    QSet<QString> m_nextcloud; // roots of mounts that are Nextcloud accounts
    QJsonObject m_labels;      // menu texts in the language rclonefox runs in (empty: English)

    QString label(const char *action, const QString &english) const
    {
        const QString text = m_labels.value(QLatin1String(action)).toString();
        return text.isEmpty() ? english : text;
    }

    QStringList mountRoots()
    {
        m_nextcloud.clear();
        QFile f(QStandardPaths::writableLocation(QStandardPaths::GenericCacheLocation) + QStringLiteral("/rclonefox/overlay.json"));
        if (!f.open(QIODevice::ReadOnly)) {
            return {};
        }
        QStringList roots;
        const QJsonObject state = QJsonDocument::fromJson(f.readAll()).object();
        m_labels = state.value(QLatin1String("labels")).toObject();
        const QJsonArray mounts = state.value(QLatin1String("mounts")).toArray();
        for (const QJsonValue &v : mounts) {
            const QString root = QDir::cleanPath(v.toObject().value(QLatin1String("root")).toString());
            if (!root.isEmpty() && root != QLatin1String("/")) {
                roots.append(root);
                if (v.toObject().value(QLatin1String("nextcloud")).toBool()) {
                    m_nextcloud.insert(root);
                }
            }
        }
        return roots;
    }
};

K_PLUGIN_CLASS_WITH_JSON(RclonefoxMenu, "rclonefoxmenu.json")

#include "rclonefoxmenu.moc"
