// Antenne : fenêtre de réglages des partages (liste, création, modification, suppression).

import Adw from 'gi://Adw';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

import {ICONE, SECURITES, genererMotDePasse, nomBande, antenne, antenneJson, resume} from './commun.js';

const BANDES = [['auto', 'Automatique'], ['2.4', '2,4 GHz (portée, compatibilité)'],
    ['5', '5 GHz (débit)']];

const DEFAUT = {
    nom: '', securite: 'wpa2', masque: false, bande: 'auto', canal: 0, max_appareils: 0,
    isolation: false, adresse: '10.77.0.1/24', dns: [], arret_auto: 0, demarrage: false,
};

function comboRow(titre, sousTitre, libelles, choisi) {
    const row = new Adw.ComboRow({title: titre, subtitle: sousTitre ?? '',
        model: Gtk.StringList.new(libelles)});
    row.selected = Math.max(0, choisi);
    return row;
}

export default class AntennePreferences extends ExtensionPreferences {
    fillPreferencesWindow(fenetre) {
        fenetre.set_default_size(660, 760);
        fenetre.search_enabled = false;
        this._fenetre = fenetre;
        this._canaux = null;

        const page = new Adw.PreferencesPage({title: 'Partages', icon_name: ICONE});
        fenetre.add(page);

        this._groupe = new Adw.PreferencesGroup({
            title: 'Partages de connexion',
            description: 'Chaque partage est un réseau Wi-Fi qui partage la connexion du PC, ' +
                'sans couper son Wi-Fi. Un seul émet à la fois : allumez-le depuis le panneau ' +
                'rapide (bouton « Partage »).',
        });
        const ajouter = new Gtk.Button({icon_name: 'list-add-symbolic', valign: Gtk.Align.CENTER,
            tooltip_text: 'Nouveau partage', css_classes: ['flat']});
        ajouter.connect('clicked', () => fenetre.push_subpage(this._pageEdition(null)));
        this._groupe.set_header_suffix(ajouter);
        page.add(this._groupe);
        this._lignes = [];

        this._groupeCarte = new Adw.PreferencesGroup({title: 'Carte Wi-Fi'});
        this._ligneConnexion = new Adw.ActionRow({title: 'Connexion du PC', subtitle: '…'});
        this._ligneCanaux = new Adw.ActionRow({title: 'Canaux permis en émission', subtitle: '…'});
        this._ligneCanaux.subtitle_lines = 3;
        this._groupeCarte.add(this._ligneConnexion);
        this._groupeCarte.add(this._ligneCanaux);
        page.add(this._groupeCarte);

        this._chargerCanaux().catch(logError);
        this._recharger().catch(logError);
    }

    _toast(message) {
        this._fenetre.add_toast(new Adw.Toast({title: message, timeout: 4}));
    }

    async _chargerCanaux() {
        try {
            this._canaux = await antenneJson(['canaux']);
            const s = this._canaux.station;
            this._ligneConnexion.subtitle = s.ssid
                ? `${s.interface}, connectée à « ${s.ssid} » (canal ${s.canal})`
                : `${s.interface}, pas connectée en Wi-Fi`;
            const par = b => this._canaux.canaux.filter(c => c.bande === b).map(c => c.numero);
            const p24 = par('2.4'), p5 = par('5');
            this._ligneCanaux.subtitle =
                `2,4 GHz : ${p24.join(', ') || 'aucun'}\n5 GHz : ${p5.join(', ') || 'aucun'}` +
                (this._canaux.simultane ? '' : '\nCette carte ne sait pas émettre en restant connectée.');
        } catch (e) {
            this._canaux = {canaux: [], station: {}};
            this._ligneConnexion.subtitle = `Carte introuvable : ${e.message}`;
            this._ligneCanaux.subtitle = '—';
        }
    }

    async _recharger() {
        let donnees;
        try {
            donnees = await antenneJson(['liste', '--secrets'], {root: true});
        } catch (e) {
            this._toast(`Lecture des partages impossible : ${e.message}`);
            donnees = {partages: []};
        }
        for (const ligne of this._lignes)
            this._groupe.remove(ligne);
        this._lignes = [];
        if (!donnees.partages.length) {
            const vide = new Adw.ActionRow({title: 'Aucun partage',
                subtitle: 'Créez-en un avec le bouton +', activatable: false});
            this._groupe.add(vide);
            this._lignes.push(vide);
        }
        for (const p of donnees.partages) {
            const marques = [p.actif ? 'actif' : '', p.demarrage ? 'lancé au démarrage' : '']
                .filter(x => x).join(', ');
            const ligne = new Adw.ActionRow({title: GLib.markup_escape_text(p.nom, -1),
                subtitle: resume(p) + (marques ? ` — ${marques}` : ''), activatable: true});
            ligne.add_prefix(new Gtk.Image({icon_name: p.actif ? ICONE : 'network-wireless-symbolic'}));
            ligne.add_suffix(new Gtk.Image({icon_name: 'go-next-symbolic'}));
            ligne.connect('activated', () => this._fenetre.push_subpage(this._pageEdition(p)));
            this._groupe.add(ligne);
            this._lignes.push(ligne);
        }
    }

    _pageEdition(existant) {
        const p = {...DEFAUT, ...(existant ?? {mot_de_passe: genererMotDePasse()})};
        const contenu = new Adw.PreferencesPage();

        // Réseau
        const reseau = new Adw.PreferencesGroup({title: 'Réseau'});
        const nom = new Adw.EntryRow({title: 'Nom du réseau', text: p.nom});
        const mdp = new Adw.PasswordEntryRow({title: 'Mot de passe (8 à 63 caractères)',
            text: p.mot_de_passe ?? ''});
        const tirer = new Gtk.Button({icon_name: 'view-refresh-symbolic', valign: Gtk.Align.CENTER,
            tooltip_text: 'Tirer un mot de passe au hasard', css_classes: ['flat']});
        tirer.connect('clicked', () => {
            mdp.text = genererMotDePasse();
        });
        mdp.add_suffix(tirer);
        const securite = comboRow('Sécurité', 'WPA2 marche avec tous les appareils',
            SECURITES.map(s => s[1]), SECURITES.findIndex(s => s[0] === p.securite));
        const masque = new Adw.SwitchRow({title: 'Réseau masqué',
            subtitle: 'Le nom n’apparaît pas dans la liste des réseaux (le QR code marche quand même)',
            active: p.masque});
        const majSecurite = () => {
            mdp.sensitive = SECURITES[securite.selected][0] !== 'ouvert';
        };
        securite.connect('notify::selected', majSecurite);
        majSecurite();
        for (const r of [nom, mdp, securite, masque])
            reseau.add(r);
        contenu.add(reseau);

        // Radio
        const radio = new Adw.PreferencesGroup({title: 'Radio',
            description: 'En automatique, Antenne prend le canal de la connexion Wi-Fi du PC s’il ' +
                'a le droit d’y émettre, sinon le canal 1, 6 ou 11 le moins chargé.'});
        const bande = comboRow('Bande', null, BANDES.map(b => b[1]),
            BANDES.findIndex(b => b[0] === p.bande));
        const canal = new Adw.ComboRow({title: 'Canal'});
        let numeros = [0];
        const majCanaux = garder => {
            const b = BANDES[bande.selected][0];
            const liste = (this._canaux?.canaux ?? []).filter(c => b === 'auto' || c.bande === b);
            numeros = [0, ...liste.map(c => c.numero)];
            canal.model = Gtk.StringList.new(['Automatique',
                ...liste.map(c => `${c.numero} (${nomBande(c.bande)})`)]);
            canal.selected = Math.max(0, numeros.indexOf(garder));
        };
        bande.connect('notify::selected', () => majCanaux(numeros[canal.selected] ?? 0));
        majCanaux(p.canal);
        radio.add(bande);
        radio.add(canal);
        contenu.add(radio);

        // Appareils
        const groupeAppareils = new Adw.PreferencesGroup({title: 'Appareils'});
        const max = Adw.SpinRow.new_with_range(0, 2007, 1);
        max.title = 'Nombre maximum d’appareils';
        max.subtitle = '0 : pas de limite';
        max.value = p.max_appareils;
        const isolation = new Adw.SwitchRow({title: 'Isoler les appareils entre eux',
            subtitle: 'Ils accèdent à internet mais ne se voient pas (conseillé pour des invités)',
            active: p.isolation});
        groupeAppareils.add(max);
        groupeAppareils.add(isolation);
        contenu.add(groupeAppareils);

        // Adresses
        const adresses = new Adw.PreferencesGroup({title: 'Adresses'});
        const adresse = new Adw.EntryRow({title: 'Adresse du PC sur le partage (avec masque)',
            text: p.adresse});
        const dns = new Adw.EntryRow({title: 'Serveurs DNS (vide : automatique)',
            text: (p.dns ?? []).join(', ')});
        adresses.add(adresse);
        adresses.add(dns);
        contenu.add(adresses);

        // Démarrage et arrêt
        const cycle = new Adw.PreferencesGroup({title: 'Démarrage et arrêt'});
        const demarrage = new Adw.SwitchRow({title: 'Lancer au démarrage du PC',
            subtitle: 'Un seul partage peut l’être', active: p.demarrage});
        const arret = Adw.SpinRow.new_with_range(0, 1440, 5);
        arret.title = 'Arrêt automatique sans appareil (minutes)';
        arret.subtitle = '0 : jamais. Économise la batterie quand plus personne n’est connecté.';
        arret.value = p.arret_auto;
        cycle.add(demarrage);
        cycle.add(arret);
        contenu.add(cycle);

        // Suppression
        if (existant) {
            const zone = new Adw.PreferencesGroup();
            const supprimer = new Gtk.Button({label: 'Supprimer ce partage', halign: Gtk.Align.CENTER,
                css_classes: ['destructive-action', 'pill']});
            supprimer.connect('clicked', () => this._confirmerSuppression(existant));
            zone.add(supprimer);
            contenu.add(zone);
        }

        const enregistrer = new Gtk.Button({label: 'Enregistrer', css_classes: ['suggested-action']});
        const entete = new Adw.HeaderBar();
        entete.pack_end(enregistrer);
        const vue = new Adw.ToolbarView({content: contenu});
        vue.add_top_bar(entete);
        const navPage = new Adw.NavigationPage({title: existant ? p.nom : 'Nouveau partage',
            child: vue});

        enregistrer.connect('clicked', async () => {
            const sec = SECURITES[securite.selected][0];
            const donnees = {
                nom: nom.text.trim(), securite: sec, masque: masque.active,
                bande: BANDES[bande.selected][0], canal: numeros[canal.selected] ?? 0,
                max_appareils: Math.round(max.value), isolation: isolation.active,
                adresse: adresse.text.trim(), dns: dns.text.trim() || 'auto',
                arret_auto: Math.round(arret.value), demarrage: demarrage.active,
            };
            if (sec !== 'ouvert')
                donnees.mot_de_passe = mdp.text;
            if (!donnees.nom) {
                this._toast('Donnez un nom au réseau.');
                return;
            }
            enregistrer.sensitive = false;
            enregistrer.label = existant?.actif ? 'Relance…' : 'Enregistrement…';
            try {
                const args = existant ? ['enregistrer', existant.id] : ['enregistrer'];
                await antenne(args, {root: true, entree: JSON.stringify(donnees)});
                this._toast(existant?.actif ? 'Enregistré : partage relancé avec ces réglages.'
                    : `Partage « ${donnees.nom} » enregistré.`);
                this._fenetre.pop_subpage();
                await this._recharger();
            } catch (e) {
                this._toast(e.message);
            } finally {
                enregistrer.sensitive = true;
                enregistrer.label = 'Enregistrer';
            }
        });
        return navPage;
    }

    _confirmerSuppression(p) {
        const dialogue = new Adw.AlertDialog({
            heading: `Supprimer « ${p.nom} » ?`,
            body: p.actif ? 'Ce partage est actif : il sera arrêté et les appareils déconnectés.'
                : 'Ses réglages et son mot de passe seront effacés.',
        });
        dialogue.add_response('annuler', 'Annuler');
        dialogue.add_response('supprimer', 'Supprimer');
        dialogue.set_response_appearance('supprimer', Adw.ResponseAppearance.DESTRUCTIVE);
        dialogue.connect('response', async (_d, reponse) => {
            if (reponse !== 'supprimer')
                return;
            try {
                await antenne(['supprimer', p.id], {root: true});
                this._toast(`Partage « ${p.nom} » supprimé.`);
                this._fenetre.pop_subpage();
                await this._recharger();
            } catch (e) {
                this._toast(e.message);
            }
        });
        dialogue.present(this._fenetre);
    }
}
