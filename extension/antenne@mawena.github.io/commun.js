// Outils partagés par le bouton du panneau et la fenêtre de préférences : appels à la commande
// « antenne » (par pkexec quand il faut root ; polkit laisse passer la session active sans mot de
// passe). Les secrets passent par l'entrée standard, jamais par les arguments.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

export const ANTENNE = '/usr/bin/antenne';
export const ICONE = 'network-wireless-hotspot-symbolic';

Gio._promisify(Gio.Subprocess.prototype, 'communicate_utf8_async');
Gio._promisify(Gio.Subprocess.prototype, 'communicate_async');

function _message(erreur, code) {
    const texte = (erreur || '').trim().split('\n').filter(l => l).pop() || '';
    if (code === 126 || code === 127)
        return 'autorisation refusée';
    return texte.replace(/^antenne : /, '') || `la commande a échoué (code ${code})`;
}

/**
 * Lance « antenne <args> » et rend sa sortie (texte, ou GLib.Bytes si `binaire`).
 *
 * @param {string[]} args arguments
 * @param {object} options root (pkexec), entree (texte sur l'entrée standard), binaire
 */
export async function antenne(args, {root = false, entree = null, binaire = false} = {}) {
    const argv = root ? ['pkexec', ANTENNE, ...args] : [ANTENNE, ...args];
    let drapeaux = Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE;
    if (entree !== null)
        drapeaux |= Gio.SubprocessFlags.STDIN_PIPE;
    const proc = Gio.Subprocess.new(argv, drapeaux);
    if (binaire) {
        const [sortie, erreur] = await proc.communicate_async(null, null);
        if (!proc.get_successful())
            throw new Error(_message(new TextDecoder().decode(erreur?.toArray() ?? []),
                proc.get_exit_status()));
        return sortie;
    }
    const [sortie, erreur] = await proc.communicate_utf8_async(entree, null);
    if (!proc.get_successful())
        throw new Error(_message(erreur, proc.get_exit_status()));
    return sortie ?? '';
}

export async function antenneJson(args, options = {}) {
    return JSON.parse(await antenne([...args, '--json'], options));
}

const ALPHABET = 'abcdefghjkmnpqrstuvwxyz23456789';

export function genererMotDePasse(longueur = 12) {
    let mdp = '';
    for (let i = 0; i < longueur; i++)
        mdp += ALPHABET[GLib.random_int_range(0, ALPHABET.length)];
    return mdp;
}

export const SECURITES = [
    ['wpa2', 'WPA2'],
    ['wpa2-wpa3', 'WPA2/WPA3'],
    ['wpa3', 'WPA3'],
    ['ouvert', 'Ouvert'],
];

export function nomBande(bande) {
    return {'2.4': '2,4 GHz', '5': '5 GHz'}[bande] ?? 'automatique';
}

export function resume(p) {
    const securite = SECURITES.find(s => s[0] === p.securite)?.[1] ?? p.securite;
    const canal = p.canal ? `canal ${p.canal}` : 'canal automatique';
    const bande = p.bande === 'auto' ? '' : `, ${nomBande(p.bande)}`;
    return `${securite}${bande}, ${canal}`;
}

export function appareils(n) {
    return `${n} appareil${n > 1 ? 's' : ''}`;
}
