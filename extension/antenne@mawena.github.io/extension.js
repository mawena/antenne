// Antenne : bouton « Partage » du panneau rapide de GNOME.
// Allume ou éteint le partage, choisit le partage, montre le mot de passe et un QR code, liste les
// appareils connectés (et les exclut), ouvre les réglages. L'état vient de /run/antenne/etat.json,
// réécrit par le service à chaque changement.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Gio from 'gi://Gio';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as ModalDialog from 'resource:///org/gnome/shell/ui/modalDialog.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {QuickMenuToggle, SystemIndicator} from 'resource:///org/gnome/shell/ui/quickSettings.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {ICONE, appareils, nomBande, antenne, antenneJson} from './commun.js';

const DOSSIER = '/run/antenne';

Gio._promisify(Gio.File.prototype, 'load_contents_async');

const DialogueQR = GObject.registerClass(
class DialogueQR extends ModalDialog.ModalDialog {
    _init(nom, motDePasse, png) {
        super._init({styleClass: 'antenne-qr'});
        const boite = new St.BoxLayout({vertical: true, style_class: 'antenne-qr-boite',
            x_align: Clutter.ActorAlign.CENTER});
        boite.add_child(new St.Label({text: nom, style_class: 'antenne-qr-titre',
            x_align: Clutter.ActorAlign.CENTER}));
        const cadre = new St.Bin({style_class: 'antenne-qr-image', x_align: Clutter.ActorAlign.CENTER});
        cadre.set_child(new St.Icon({gicon: Gio.BytesIcon.new(png), icon_size: 300}));
        boite.add_child(cadre);
        boite.add_child(new St.Label({
            text: motDePasse ? `Mot de passe : ${motDePasse}` : 'Réseau ouvert, sans mot de passe',
            style_class: 'antenne-qr-mdp', x_align: Clutter.ActorAlign.CENTER,
        }));
        boite.add_child(new St.Label({text: 'Visez ce code avec l’appareil photo du téléphone.',
            style_class: 'antenne-qr-aide', x_align: Clutter.ActorAlign.CENTER}));
        this.contentLayout.add_child(boite);
        this.addButton({label: 'Fermer', action: () => this.close(), key: Clutter.KEY_Escape,
            default: true});
    }
});

const ToggleAntenne = GObject.registerClass(
class ToggleAntenne extends QuickMenuToggle {
    _init(extension) {
        super._init({title: 'Partage', subtitle: '', iconName: ICONE, toggleMode: false});
        this._extension = extension;
        this._etat = null;
        this._liste = null;
        this._occupe = false;
        this._secret = null; // {cle, mdp} du partage actif
        this._delai = 0;
        this._detruit = false;

        this.menu.setHeader(ICONE, 'Partage de connexion', '');
        this._partages = new PopupMenu.PopupMenuSection();
        this._infos = new PopupMenu.PopupMenuSection();
        this._appareils = new PopupMenu.PopupMenuSection();
        this.menu.addMenuItem(this._partages);
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this.menu.addMenuItem(this._infos);
        this.menu.addMenuItem(this._appareils);
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this.menu.addAction('Réglages des partages…', () => this._extension.openPreferences());

        this.connect('clicked', () => this._basculer().catch(logError));
        this.menu.connect('open-state-changed', (_menu, ouvert) => {
            if (ouvert)
                this._rafraichir(true).catch(logError);
        });

        try {
            this._moniteur = Gio.File.new_for_path(DOSSIER).monitor_directory(
                Gio.FileMonitorFlags.WATCH_MOVES, null);
            this._moniteur.connect('changed', (_m, fichier, autre) => {
                const noms = [fichier?.get_basename(), autre?.get_basename()];
                if (noms.includes('etat.json'))
                    this._planifier();
            });
        } catch (e) {
            logError(e, 'Antenne : surveillance de /run/antenne impossible');
        }
        this._rafraichir(true).catch(logError);
    }

    _planifier() {
        if (this._delai)
            return;
        this._delai = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 300, () => {
            this._delai = 0;
            this._rafraichir(false).catch(logError);
            return GLib.SOURCE_REMOVE;
        });
    }

    async _lireEtat() {
        try {
            const [contenu] = await Gio.File.new_for_path(`${DOSSIER}/etat.json`)
                .load_contents_async(null);
            return JSON.parse(new TextDecoder().decode(contenu));
        } catch {
            return null;
        }
    }

    async _rafraichir(complet) {
        const etat = await this._lireEtat();
        if (complet || !this._liste || (etat?.id ?? null) !== (this._etat?.id ?? null)) {
            try {
                this._liste = await antenneJson(['liste']);
            } catch (e) {
                this._liste = {partages: [], actif: null, dernier: null, erreur: e.message};
            }
        }
        if (this._detruit)
            return;
        this._etat = etat;
        if (!etat)
            this._secret = null;
        this._maj();
        if (etat && this.menu.isOpen && etat.securite !== 'ouvert')
            await this._chargerSecret();
    }

    _cleSecret() {
        return this._etat ? `${this._etat.id}:${this._etat.debut}` : null;
    }

    async _chargerSecret() {
        const cle = this._cleSecret();
        if (!cle || this._secret?.cle === cle)
            return;
        try {
            const p = await antenneJson(['afficher', this._etat.id, '--secrets'], {root: true});
            if (!this._detruit && this._cleSecret() === cle) {
                this._secret = {cle, mdp: p.mot_de_passe};
                this._maj();
            }
        } catch (e) {
            logError(e, 'Antenne : lecture du mot de passe');
        }
    }

    _maj() {
        const etat = this._etat;
        const partages = this._liste?.partages ?? [];
        this.checked = Boolean(etat);
        if (this._occupe)
            this.subtitle = this._occupe;
        else if (etat)
            this.subtitle = `${etat.nom} · ${appareils(etat.appareils.length)}`;
        else
            this.subtitle = partages.length ? 'Éteint' : 'Aucun partage';
        this.menu.setHeader(ICONE, 'Partage de connexion', etat
            ? `${etat.nom} · canal ${etat.canal} (${nomBande(etat.bande)}) · partage « ${etat.connexion} »`
            : 'Partage la connexion du PC sans couper son Wi-Fi');

        // Partages
        this._partages.removeAll();
        for (const p of partages) {
            const item = new PopupMenu.PopupMenuItem(p.nom);
            item.setOrnament(etat?.id === p.id ? PopupMenu.Ornament.CHECK : PopupMenu.Ornament.NONE);
            item.connect('activate', () => {
                if (etat?.id !== p.id)
                    this._executer(['demarrer', p.id], 'Démarrage…').catch(logError);
            });
            this._partages.addMenuItem(item);
        }
        if (!partages.length) {
            this._partages.addAction('Créer un partage…', () => this._extension.openPreferences());
            if (this._liste?.erreur) {
                const item = new PopupMenu.PopupMenuItem(this._liste.erreur, {reactive: false});
                this._partages.addMenuItem(item);
            }
        }

        // Mot de passe et QR code
        this._infos.removeAll();
        if (etat) {
            if (etat.securite !== 'ouvert') {
                const mdp = this._secret?.mdp;
                const item = new PopupMenu.PopupImageMenuItem(
                    mdp ? `Mot de passe : ${mdp}` : 'Mot de passe : …', 'edit-copy-symbolic');
                item.connect('activate', () => {
                    if (!mdp)
                        return;
                    St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, mdp);
                    Main.notify('Antenne', 'Mot de passe copié.');
                });
                this._infos.addMenuItem(item);
            }
            this._infos.addAction('Afficher le QR code', () => this._montrerQR().catch(logError),
                'view-grid-symbolic');
        }

        // Appareils
        this._appareils.removeAll();
        if (etat) {
            const liste = etat.appareils;
            this._appareils.addMenuItem(new PopupMenu.PopupSeparatorMenuItem(
                liste.length ? `Appareils connectés (${liste.length})` : 'Aucun appareil connecté'));
            for (const ap of liste)
                this._appareils.addMenuItem(this._itemAppareil(ap));
        }
    }

    _itemAppareil(ap) {
        const item = new PopupMenu.PopupBaseMenuItem({activate: false, can_focus: false});
        const textes = new St.BoxLayout({vertical: true, x_expand: true});
        textes.add_child(new St.Label({text: ap.nom || 'Appareil sans nom'}));
        textes.add_child(new St.Label({text: [ap.ip, ap.mac].filter(x => x).join(' · '),
            style_class: 'antenne-appareil-detail'}));
        item.add_child(textes);
        const bouton = new St.Button({
            style_class: 'icon-button antenne-exclure', can_focus: true,
            child: new St.Icon({icon_name: 'action-unavailable-symbolic', icon_size: 16}),
            accessible_name: 'Exclure cet appareil',
        });
        bouton.connect('clicked', () => this._executer(['exclure', ap.mac], null, () =>
            Main.notify('Antenne', `${ap.nom || ap.mac} est exclu jusqu’à l’arrêt du partage.`))
            .catch(logError));
        item.add_child(bouton);
        return item;
    }

    async _executer(args, attente, apres = null) {
        if (this._occupe)
            return;
        this._occupe = attente;
        if (attente)
            this._maj();
        try {
            await antenne(args, {root: true});
            apres?.();
        } catch (e) {
            Main.notifyError('Antenne', e.message);
        } finally {
            this._occupe = false;
            if (!this._detruit)
                await this._rafraichir(true);
        }
    }

    async _basculer() {
        if (this._occupe)
            return;
        if (this._etat) {
            await this._executer(['arreter'], 'Arrêt…');
            return;
        }
        if (!this._liste?.partages?.length) {
            this._extension.openPreferences();
            return;
        }
        await this._executer(['demarrer'], 'Démarrage…');
    }

    async _montrerQR() {
        const etat = this._etat;
        if (!etat)
            return;
        try {
            const png = await antenne(['qr', etat.id, '--png'], {root: true, binaire: true});
            await this._chargerSecret();
            new DialogueQR(etat.nom, etat.securite === 'ouvert' ? null : this._secret?.mdp, png).open();
        } catch (e) {
            Main.notifyError('Antenne', `QR code impossible : ${e.message}`);
        }
    }

    destroy() {
        this._detruit = true;
        if (this._delai)
            GLib.source_remove(this._delai);
        this._delai = 0;
        this._moniteur?.cancel();
        this._moniteur = null;
        super.destroy();
    }
});

const Indicateur = GObject.registerClass(
class Indicateur extends SystemIndicator {
    _init(extension) {
        super._init();
        this._icone = this._addIndicator();
        this._icone.icon_name = ICONE;
        this._icone.visible = false;
        this._toggle = new ToggleAntenne(extension);
        this._toggle.connect('notify::checked', () => {
            this._icone.visible = this._toggle.checked;
        });
        this.quickSettingsItems.push(this._toggle);
    }

    destroy() {
        this.quickSettingsItems.forEach(item => item.destroy());
        this.quickSettingsItems = [];
        super.destroy();
    }
});

export default class AntenneExtension extends Extension {
    enable() {
        this._indicateur = new Indicateur(this);
        Main.panel.statusArea.quickSettings.addExternalIndicator(this._indicateur);
    }

    disable() {
        this._indicateur?.destroy();
        this._indicateur = null;
    }
}
