"""French texts. The English text is the key (see i18n.py). Placeholders in {braces} must stay
exactly as they are; tests/test_i18n.py checks that every English text has one, with the same placeholders."""

FR = {
    '(error code {code})':
        "(code d'erreur {code})",
    '1 hour':
        '1 heure',
    "1. Go to console.cloud.google.com and sign in with your Google account.\n2. Make a new project (any name, for example 'Underlay Notes').\n3. APIs & Services > Library: search 'Google Calendar API' and click Enable.\n4. Google Auth Platform (OAuth consent screen): Get started. App name 'Underlay Notes', your address as support and contact address, audience 'External'.\n5. Audience: click 'Publish app' so it's 'In production'. Otherwise Google signs you out every 7 days. You don't need Google's verification for your own use.\n6. Clients: Create client, type 'Desktop app', name 'Underlay Notes'. Download the JSON file.\n7. Here: 'Choose client file…', pick that JSON file, then 'Sign in with Google'.\n\nOn Google's page you'll see 'Google hasn't verified this app'. That's expected for your own app: click Advanced > Go to Underlay Notes, and allow both calendar permissions.":
        "1. Allez sur console.cloud.google.com et connectez-vous avec votre compte Google.\n2. Créez un nouveau projet (n'importe quel nom, par exemple « Underlay Notes »).\n3. APIs & Services > Library : cherchez « Google Calendar API » et cliquez sur Enable.\n4. Google Auth Platform (OAuth consent screen) : Get started. Nom de l'application « Underlay Notes », votre adresse comme adresse d'assistance et de contact, audience « External ».\n5. Audience : cliquez sur « Publish app » pour qu'elle soit « In production ». Sinon Google vous déconnecte tous les 7 jours. Pour votre propre usage, la vérification par Google n'est pas nécessaire.\n6. Clients : Create client, type « Desktop app », nom « Underlay Notes ». Téléchargez le fichier JSON.\n7. Ici : « Choisir le fichier client… », choisissez ce fichier JSON, puis « Se connecter avec Google ».\n\nSur la page de Google, vous verrez « Google hasn't verified this app ». C'est normal pour votre propre application : cliquez sur Advanced > Go to Underlay Notes, et autorisez les deux accès à l'agenda.",
    "1. Open Proton Calendar in your browser (calendar.proton.me).\n2. Next to the calendar on the left, click ⋮ > Share.\n3. Under 'Share with anyone', choose 'Full view' and click 'Create link'.\n4. Copy the link and paste it here.\n\nAnyone with this link can see the calendar, so keep it to yourself. In Proton you can switch the link off again at any time. Other calendars work too: use their secret iCal (.ics) address.":
        "1. Ouvrez Proton Calendar dans votre navigateur (calendar.proton.me).\n2. À côté de l'agenda, à gauche, cliquez sur ⋮ > Partager.\n3. Sous « Partager avec tout le monde », choisissez « Affichage complet » et cliquez sur « Créer un lien ».\n4. Copiez le lien et collez-le ici.\n\nToute personne qui a ce lien peut voir l'agenda : gardez-le pour vous. Dans Proton, vous pouvez désactiver le lien à tout moment. D'autres agendas fonctionnent aussi : utilisez leur adresse iCal (.ics) secrète.",
    '10 minutes':
        '10 minutes',
    '3 hours':
        '3 heures',
    '30 minutes':
        '30 minutes',
    '5 minutes':
        '5 minutes',
    "A calendar link can't be written to.":
        "Un lien d'agenda ne peut pas être modifié.",
    'A few choices':
        'Quelques choix',
    'A new story arrives at these times. The stories are in Dutch.':
        'Une nouvelle histoire arrive à ces heures. Les histoires sont en néerlandais.',
    'A short Bible story in a note, three times a day (in Dutch)':
        'Une courte histoire de la Bible dans une note, trois fois par jour (en néerlandais)',
    'A sync is running. Try again in a moment.':
        'Une synchronisation est en cours. Réessayez dans un instant.',
    'About {app}':
        'À propos de {app}',
    'Account':
        'Compte',
    'Acrylic (like Windows 11 menus)':
        'Acrylique (comme les menus de Windows 11)',
    'Aero blur (Windows 7 style)':
        'Flou Aero (style Windows 7)',
    'Aero glass (Windows 7)':
        'Verre Aero (Windows 7)',
    'Aero glass colour':
        'Couleur du verre Aero',
    'Aero glass: clear, no writing panel':
        "Verre Aero : transparent, sans panneau d'écriture",
    'Afternoon':
        'Après-midi',
    'Alarm clock':
        'Réveil',
    'Alert me':
        "M'avertir",
    "All calendars in Outlook (click 'Find my calendars' to leave some out)":
        "Tous les agendas d'Outlook (cliquez sur « Trouver mes agendas » pour en exclure)",
    'All notes':
        'Toutes les notes',
    'All notes…':
        'Toutes les notes…',
    'Always show the buttons':
        'Toujours afficher les boutons',
    'Another Bible story':
        'Une autre histoire de la Bible',
    'Another story':
        'Une autre histoire',
    'Appearance…':
        'Apparence…',
    'Appointments from the calendar behind this link come in as notes and follow changes made there. This works one way only: reminders you make in Underlay Notes stay here. Proton Calendar can only share this way.':
        "Les rendez-vous de l'agenda derrière ce lien arrivent sous forme de notes et suivent les modifications faites là-bas. Cela ne marche que dans un sens : les rappels que vous créez dans Underlay Notes restent ici. Proton Calendar ne peut partager que de cette façon.",
    'Appointments then show up as notes, and reminders you set on a note go into your calendar. You can change this later: right-click the tray icon > Calendar sync.':
        "Les rendez-vous apparaissent alors sous forme de notes, et les rappels que vous mettez sur une note vont dans votre agenda. Vous pourrez changer cela plus tard : clic droit sur l'icône près de l'horloge > Synchroniser l'agenda.",
    'Archived':
        'Archivée',
    'Archived notes':
        'Notes archivées',
    'At the time itself':
        "À l'heure même",
    'Attachments skipped (missing, too large or not a normal image): {n}.':
        'Pièces jointes ignorées (manquantes, trop grandes ou pas une image normale) : {n}.',
    'Automatic':
        'Automatique',
    'Automatic (follow Windows)':
        'Automatique (comme Windows)',
    'Automatic daily backup':
        'Sauvegarde quotidienne automatique',
    'Back':
        'Retour',
    'Back up now':
        'Sauvegarder maintenant',
    'Background':
        'Fond',
    'Background makes only the card see-through; text stays solid. Whole note fades everything, text included.':
        '« Fond » rend seulement la carte transparente ; le texte reste net. « Note entière » rend tout transparent, texte compris.',
    'Backup':
        'Sauvegarde',
    'Backup failed: {error} Underlay Notes tries again later. Your notes themselves are fine.':
        'La sauvegarde a échoué : {error} Underlay Notes réessaiera plus tard. Vos notes elles-mêmes sont intactes.',
    'Backup folder':
        'Dossier de sauvegarde',
    'Backup restored: {n} notes. Your notes from before are in {file}.':
        "Sauvegarde restaurée : {n} notes. Vos notes d'avant sont dans {file}.",
    'Backup saved: {file}':
        'Sauvegarde enregistrée : {file}',
    'Backups work again.':
        'Les sauvegardes fonctionnent à nouveau.',
    'Basil':
        'Basilic',
    'Bell':
        'Cloche',
    'Bible story':
        'Histoire de la Bible',
    'Bible story 3 times a day':
        'Histoire de la Bible 3 fois par jour',
    'Bible story times':
        'Heures des histoires de la Bible',
    'Blue':
        'Bleu',
    'Blur behind the note':
        'Flou derrière la note',
    "Blur works on Windows 10 and 11, and needs the background to be partly transparent. Acrylic can feel a bit laggy while dragging on some PCs; Aero blur doesn't.":
        "Le flou fonctionne sous Windows 10 et 11, et demande un fond en partie transparent. L'acrylique peut sembler un peu lent quand on fait glisser une note sur certains PC ; le flou Aero, non.",
    'Bold titles':
        'Titres en gras',
    'Bring in appointments':
        'Récupérer les rendez-vous',
    'Bring in the appointments from this link':
        'Récupérer les rendez-vous de ce lien',
    'Bring notes back on screen':
        "Ramener les notes à l'écran",
    'Brown':
        'Marron',
    'Buttons':
        'Boutons',
    'Calendar link':
        "Lien d'agenda",
    'Calendar settings…':
        "Réglages de l'agenda…",
    'Calendar sync':
        "Synchroniser l'agenda",
    'Calendars to bring in:':
        'Agendas à récupérer :',
    'Calendars to sync:':
        'Agendas à synchroniser :',
    'Cancel':
        'Annuler',
    'Change my colour with the dot at the top':
        'Changez ma couleur avec le point en haut',
    'Change reminder…':
        'Modifier le rappel…',
    'Change the reminder':
        'Modifier le rappel',
    'Changed {date}':
        'Modifiée le {date}',
    'Changes apply to your notes right away. The preview imitates the Windows blur; the real notes use the real one.':
        "Les changements s'appliquent tout de suite à vos notes. L'aperçu imite le flou de Windows ; les vraies notes utilisent le vrai.",
    'Check for updates automatically':
        'Rechercher les mises à jour automatiquement',
    'Check for updates now':
        'Rechercher les mises à jour maintenant',
    'Choose a WAV file…':
        'Choisir un fichier WAV…',
    'Choose a sound':
        'Choisir un son',
    'Choose backup folder…':
        'Choisir le dossier de sauvegarde…',
    'Choose client file…':
        'Choisir le fichier client…',
    'Choose folder…':
        'Choisir un dossier…',
    'Choose them in Outlook settings.':
        "Choisissez-les dans les réglages d'Outlook.",
    'Choose zip file…':
        'Choisir un fichier zip…',
    'Chosen':
        'Choisi',
    'Classic Outlook could not be opened. Is it installed and set up?':
        "Impossible d'ouvrir Outlook classique. Est-il installé et configuré ?",
    "Classic Outlook wasn't found on this PC. The new Outlook app doesn't work with this sync.":
        'Outlook classique est introuvable sur ce PC. La nouvelle application Outlook ne fonctionne pas avec cette synchronisation.',
    'Click here to add text':
        'Cliquez ici pour écrire',
    'Click to view':
        'Cliquez pour voir',
    'Client':
        'Client',
    'Client file (*.json)':
        'Fichier client (*.json)',
    'Close':
        'Fermer',
    'Close search (Esc)':
        'Fermer la recherche (Échap)',
    'Coffee beans':
        'Grains de café',
    'Colour':
        'Couleur',
    'Colourful':
        'Coloré',
    'Connect a calendar?':
        'Connecter un agenda ?',
    'Context menu glass: dark (acrylic)':
        'Verre du menu contextuel : sombre (acrylique)',
    'Context menu glass: light (acrylic)':
        'Verre du menu contextuel : clair (acrylique)',
    'Context menu: dark':
        'Menu contextuel : sombre',
    'Context menu: follow Windows light/dark':
        'Menu contextuel : clair/sombre comme Windows',
    'Context menu: light':
        'Menu contextuel : clair',
    'Copies a short technical report (no appointment titles) to paste into a message.':
        'Copie un court rapport technique (sans titres de rendez-vous) à coller dans un message.',
    'Copy diagnosis':
        'Copier le diagnostic',
    "Could not change 'Start with Windows'.":
        'Impossible de modifier « Démarrer avec Windows ».',
    'Could not write in {folder}.':
        "Impossible d'écrire dans {folder}.",
    'Custom':
        'Personnalisé',
    'Dark':
        'Sombre',
    'Dark blue':
        'Bleu foncé',
    'Delete in Google Calendar too':
        'Supprimer aussi dans Google Agenda',
    'Delete in Outlook too':
        'Supprimer aussi dans Outlook',
    'Delete note…':
        'Supprimer la note…',
    'Delete there too':
        'Supprimer là-bas aussi',
    'Delete {what}?\n\nRecent backups still contain it.':
        'Supprimer {what} ?\n\nLes sauvegardes récentes la contiennent encore.',
    'Delete…':
        'Supprimer…',
    'Does not repeat':
        'Ne se répète pas',
    'Done':
        'Fait',
    'Dot in the title bar':
        'Point dans la barre de titre',
    'Downloading {app} {version}…':
        'Téléchargement de {app} {version}…',
    'Evening':
        'Soir',
    'Every day':
        'Tous les jours',
    'Every month':
        'Tous les mois',
    'Every week':
        'Toutes les semaines',
    'Every weekday (Mon to Fri)':
        'Chaque jour de semaine (lun. à ven.)',
    'Every year':
        'Tous les ans',
    'Files ignored because their name or type looked unsafe: {n}.':
        'Fichiers ignorés parce que leur nom ou leur type semblait dangereux : {n}.',
    'Find my calendars':
        'Trouver mes agendas',
    'Font':
        'Police',
    'Forget the link':
        'Oublier le lien',
    'Frosted white writing area inside the glass':
        "Zone d'écriture blanc givré dans le verre",
    'Gentle rise':
        'Montée douce',
    'Getting started':
        'Pour commencer',
    'Getting started…':
        'Pour commencer…',
    'GitHub answered with an error ({code}).':
        'GitHub a répondu par une erreur ({code}).',
    "GitHub couldn't be reached. Is the internet connection working?":
        'GitHub est injoignable. La connexion internet fonctionne-t-elle ?',
    'Glass':
        'Verre',
    'Glass colour':
        'Couleur du verre',
    'Go back to Underlay Notes and try again.':
        'Retournez dans Underlay Notes et réessayez.',
    'Good to know':
        'Bon à savoir',
    'Google Calendar':
        'Google Agenda',
    'Google Calendar appointments':
        'Rendez-vous de Google Agenda',
    'Google Calendar settings…':
        'Réglages de Google Agenda…',
    'Google Calendar sync':
        'Synchronisation avec Google Agenda',
    'Google Calendar sync done: {new} new, {upd} updated, {out} sent to Google.':
        'Google Agenda synchronisé : {new} nouveaux, {upd} mis à jour, {out} envoyés à Google.',
    'Google Calendar sync is off':
        'La synchronisation avec Google Agenda est désactivée',
    'Google Calendar sync is off. Turn it on in the tray menu to see reminders in your Google Calendar.':
        "La synchronisation avec Google Agenda est désactivée. Activez-la dans le menu de l'icône pour voir les rappels dans votre Google Agenda.",
    "Google Calendar sync is off. Turn it on with 'Google Calendar settings…' below.":
        'La synchronisation avec Google Agenda est désactivée. Activez-la avec « Réglages de Google Agenda… » ci-dessous.',
    'Google Keep colours':
        'Couleurs de Google Keep',
    'Google Takeout zip':
        'Zip de Google Takeout',
    'Google account':
        'Compte Google',
    "Google couldn't be reached. Is the internet connection working? It will try again in a few minutes.":
        'Google est injoignable. La connexion internet fonctionne-t-elle ? Nouvel essai dans quelques minutes.',
    "Google didn't answer. It will try again in a few minutes.":
        "Google n'a pas répondu. Nouvel essai dans quelques minutes.",
    "Google doesn't recognise the client from Google Cloud Console any more. Choose the client file again and sign in.":
        'Google ne reconnaît plus le client de Google Cloud Console. Choisissez à nouveau le fichier client et connectez-vous.',
    'Google only lets apps into your calendar with their own key. Making one is free and takes about 10 minutes, once:':
        "Google ne laisse entrer les applications dans votre agenda qu'avec leur propre clé. En créer une est gratuit et prend environ 10 minutes, une seule fois :",
    'Google refused this calendar change ({reason}).':
        "Google a refusé cette modification de l'agenda ({reason}).",
    'Google reported an error ({code}).':
        'Google a signalé une erreur ({code}).',
    "Google sent back an event Underlay Notes couldn't read.":
        "Google a renvoyé un événement qu'Underlay Notes n'a pas pu lire.",
    'Google sign-in expired. Sign in again in Google Calendar settings.':
        'La connexion à Google a expiré. Reconnectez-vous dans les réglages de Google Agenda.',
    "Google sign-in expired. Sign in again in Google Calendar settings. If this happens every week, set your Google Cloud app to 'In production' (see the README).":
        'La connexion à Google a expiré. Reconnectez-vous dans les réglages de Google Agenda. Si cela arrive chaque semaine, mettez votre application Google Cloud « In production » (voir le README).',
    'Google sign-in failed ({error}).':
        'La connexion à Google a échoué ({error}).',
    'Google sync failed ({name}).':
        'La synchronisation avec Google a échoué ({name}).',
    'Green':
        'Vert',
    'Grey':
        'Gris',
    'Groceries':
        'Courses',
    "Here you'll find the appointments from your Google Calendar, each as a note with a reminder.":
        'Vous trouverez ici les rendez-vous de votre Google Agenda, chacun sous forme de note avec un rappel.',
    "Here you'll find the appointments from your Outlook calendar (Agenda), each as a note with a reminder. Outlook's own 'Notes' are not used.":
        "Vous trouverez ici les rendez-vous de votre agenda Outlook (Calendrier), chacun sous forme de note avec un rappel. Les « Notes » d'Outlook ne sont pas utilisées.",
    "Here you'll find the appointments from your {calendar} calendar, each as a note with a reminder.":
        'Vous trouverez ici les rendez-vous de votre agenda {calendar}, chacun sous forme de note avec un rappel.',
    'Hide':
        'Masquer',
    'Hide from desktop':
        'Retirer du bureau',
    'Hover over a note for its buttons: colour, reminder, a new note, and ⋯ for everything else.':
        'Survolez une note pour voir ses boutons : couleur, rappel, nouvelle note, et ⋯ pour tout le reste.',
    'How do I get one?':
        'Comment en obtenir un ?',
    'If Outlook is open it can show its own reminder as well, so you may get two for the same appointment.':
        'Si Outlook est ouvert, il peut aussi afficher son propre rappel : vous pouvez donc en recevoir deux pour le même rendez-vous.',
    'Images copied: {n}.':
        'Images copiées : {n}.',
    'Import failed.\n\n{error}':
        "L'importation a échoué.\n\n{error}",
    'Import failed: unexpected error (see errors.log).':
        "L'importation a échoué : erreur inattendue (voir errors.log).",
    'Import failed: unexpected error ({name}).\nDetails are in {log}':
        "L'importation a échoué : erreur inattendue ({name}).\nLes détails sont dans {log}",
    'Import failed: {error}':
        "L'importation a échoué : {error}",
    'Import finished':
        'Importation terminée',
    'Import finished: nothing new to import.':
        'Importation terminée : rien de nouveau à importer.',
    'Import from Google Keep':
        'Importer depuis Google Keep',
    'Import from Google Keep…':
        'Importer depuis Google Keep…',
    'Imported {n} note(s) ({d} pinned, now on the desktop).':
        '{n} note(s) importée(s) ({d} épinglée(s), maintenant sur le bureau).',
    'Imported {n} note(s).':
        '{n} note(s) importée(s).',
    'In 1 hour':
        'Dans 1 heure',
    'Jump to the end':
        'Aller à la fin',
    'Jump to the top':
        'Aller au début',
    'Keep Engine is now called {app}. All your notes and settings came along.':
        "Keep Engine s'appelle maintenant {app}. Toutes vos notes et vos réglages ont suivi.",
    'Keep Engine is still running. Close it first: right-click its yellow icon next to the clock and choose Quit. Then start {app} again.':
        "Keep Engine est encore ouvert. Fermez-le d'abord : clic droit sur son icône jaune près de l'horloge, puis Quitter. Relancez ensuite {app}.",
    'Keep it in Google Calendar':
        'Le garder dans Google Agenda',
    'Keep it in Outlook':
        'Le garder dans Outlook',
    'Keep it there':
        'Le garder là-bas',
    'Keep ringing until I respond (at most 2 minutes)':
        "Sonner jusqu'à ce que je réponde (2 minutes au plus)",
    'Kitchen timer ding':
        'Ding de minuteur de cuisine',
    'Language':
        'Langue',
    'Last backup failed, retrying':
        'Dernière sauvegarde échouée, nouvel essai',
    'Last backup: {when}':
        'Dernière sauvegarde : {when}',
    'Last sync failed: {error}':
        'Dernière synchronisation échouée : {error}',
    'Last synced at {time}':
        'Dernière synchronisation à {time}',
    'Later':
        'Plus tard',
    'Lemons':
        'Citrons',
    'Let Google Calendar remind me too for reminders made in Underlay Notes\n(also on my phone)':
        'Que Google Agenda me rappelle aussi les rappels créés dans Underlay Notes\n(aussi sur mon téléphone)',
    'Let Outlook remind me too for reminders made in Underlay Notes\n(also on my phone)':
        "Qu'Outlook me rappelle aussi les rappels créés dans Underlay Notes\n(aussi sur mon téléphone)",
    'Light':
        'Clair',
    'List item':
        'Élément de liste',
    'Lock note positions':
        'Verrouiller la position des notes',
    'Long notes remember where you were. Ctrl+F searches inside a note.':
        'Les longues notes se souviennent où vous étiez. Ctrl+F cherche dans une note.',
    "Looking for an update didn't work.":
        "La recherche de mise à jour n'a pas fonctionné.",
    'Main calendar':
        'Agenda principal',
    'Make a new note with +':
        'Créez une nouvelle note avec +',
    'Marimba':
        'Marimba',
    'Microsoft account':
        'Compte Microsoft',
    "Microsoft couldn't be reached. Is the internet connection working? It will try again in a few minutes.":
        'Microsoft est injoignable. La connexion internet fonctionne-t-elle ? Nouvel essai dans quelques minutes.',
    "Microsoft didn't answer. It will try again in a few minutes.":
        "Microsoft n'a pas répondu. Nouvel essai dans quelques minutes.",
    'Microsoft refused this calendar change ({reason}).':
        "Microsoft a refusé cette modification de l'agenda ({reason}).",
    'Microsoft reported an error ({code}).':
        'Microsoft a signalé une erreur ({code}).',
    "Microsoft sent back an appointment Underlay Notes couldn't read.":
        "Microsoft a renvoyé un rendez-vous qu'Underlay Notes n'a pas pu lire.",
    'Microsoft sign-in expired. Sign in again in the calendar settings.':
        "La connexion à Microsoft a expiré. Reconnectez-vous dans les réglages de l'agenda.",
    'Microsoft sign-in failed ({error}).':
        'La connexion à Microsoft a échoué ({error}).',
    "Microsoft sign-in isn't set up in this copy of Underlay Notes.":
        "La connexion à Microsoft n'est pas configurée dans cette version d'Underlay Notes.",
    'Microsoft sync failed ({name}).':
        'La synchronisation avec Microsoft a échoué ({name}).',
    'Missed reminder':
        'Rappel manqué',
    'Morning':
        'Matin',
    'My sound: {name}':
        'Mon son : {name}',
    'NOT encrypted (development mode, not Windows)':
        'NON chiffré (mode développement, pas Windows)',
    'New afternoon story: {title}':
        "Nouvelle histoire de l'après-midi : {title}",
    'New evening story: {title}':
        'Nouvelle histoire du soir : {title}',
    'New morning story: {title}':
        'Nouvelle histoire du matin : {title}',
    'New note':
        'Nouvelle note',
    'New reminders go to':
        'Les nouveaux rappels vont dans',
    'Next':
        'Suivant',
    'Next Monday 9:00':
        'Lundi prochain 9:00',
    'Next match (Enter)':
        'Résultat suivant (Entrée)',
    'Next story at {time}':
        'Prochaine histoire à {time}',
    "No Google Keep notes were found here. Pick the Takeout zip or the 'Keep' folder inside it.":
        "Aucune note Google Keep trouvée ici. Choisissez le zip Takeout ou le dossier « Keep » qu'il contient.",
    'No appointments found in the next {n} days in the chosen calendars.':
        'Aucun rendez-vous dans les {n} prochains jours dans les agendas choisis.',
    "No appointments found in the next {n} days. Add one to your Outlook calendar and press 'Sync now'.":
        'Aucun rendez-vous dans les {n} prochains jours. Ajoutez-en un dans votre agenda Outlook et appuyez sur « Synchroniser maintenant ».',
    'No backup made yet':
        'Pas encore de sauvegarde',
    'No calendar link yet':
        "Pas encore de lien d'agenda",
    'No calendar was found in this Microsoft account.':
        'Aucun agenda trouvé dans ce compte Microsoft.',
    'No calendar, just notes':
        "Pas d'agenda, juste des notes",
    'No calendars found.':
        'Aucun agenda trouvé.',
    'No notes here.':
        'Aucune note ici.',
    'No notes match your search.':
        'Aucune note ne correspond à votre recherche.',
    'No reminders':
        'Aucun rappel',
    'No results':
        'Aucun résultat',
    'No sound':
        'Pas de son',
    'Not chosen yet':
        'Pas encore choisi',
    'Not on the desktop':
        'Pas sur le bureau',
    'Not shown':
        'Non affiché',
    'Not signed in':
        'Non connecté',
    'Not signed in to Google':
        'Non connecté à Google',
    'Not signed in to Microsoft':
        'Non connecté à Microsoft',
    'Not synced yet':
        'Pas encore synchronisé',
    'Note colour':
        'Couleur de la note',
    'Note colour shows as':
        'La couleur de la note apparaît comme',
    'Note menu':
        'Menu de la note',
    'Notes are being saved again.':
        'Les notes sont de nouveau enregistrées.',
    'Nothing was restored: a backup of your current notes could not be made first.':
        "Rien n'a été restauré : impossible de sauvegarder d'abord vos notes actuelles.",
    'Oat milk':
        "Lait d'avoine",
    'Off':
        'Désactivé',
    'On the desktop':
        'Sur le bureau',
    "Only your main calendar (click 'Find my calendars' to add others)":
        'Seulement votre agenda principal (cliquez sur « Trouver mes agendas » pour en ajouter)',
    "Open 'All notes' to choose which other notes go on the desktop.":
        'Ouvrez « Toutes les notes » pour choisir quelles autres notes vont sur le bureau.',
    'Open All notes':
        'Ouvrir Toutes les notes',
    'Open backup folder':
        'Ouvrir le dossier de sauvegarde',
    'Open data folder':
        'Ouvrir le dossier des données',
    'Open note':
        'Ouvrir la note',
    'Open the download page':
        'Ouvrir la page de téléchargement',
    'Orange':
        'Orange',
    'Outlook':
        'Outlook',
    'Outlook (the Office program on this PC)':
        'Outlook (le programme Office sur ce PC)',
    'Outlook (the Office program)':
        'Outlook (le programme Office)',
    "Outlook and Underlay Notes run with different rights. Start both normally (not 'Run as administrator').":
        "Outlook et Underlay Notes fonctionnent avec des droits différents. Lancez-les tous les deux normalement (pas avec « Exécuter en tant qu'administrateur »).",
    'Outlook calendar appointments':
        'Rendez-vous du calendrier Outlook',
    "Outlook has appointments but wouldn't hand {n} of them over ({codes}). Use 'Copy diagnosis' in Outlook settings and send the text to whoever set this up.":
        "Outlook a des rendez-vous mais n'en a pas transmis {n} ({codes}). Utilisez « Copier le diagnostic » dans les réglages d'Outlook et envoyez le texte à la personne qui a installé ceci.",
    'Outlook refused access. If Outlook shows a question about a program wanting access, choose Allow.':
        "Outlook a refusé l'accès. Si Outlook demande si un programme peut y accéder, choisissez Autoriser.",
    'Outlook reported an error ({code}).':
        'Outlook a signalé une erreur ({code}).',
    'Outlook settings…':
        "Réglages d'Outlook…",
    'Outlook sync':
        'Synchronisation avec Outlook',
    'Outlook sync done: {new} new, {upd} updated, {out} sent to Outlook.':
        'Outlook synchronisé : {new} nouveaux, {upd} mis à jour, {out} envoyés à Outlook.',
    'Outlook sync failed ({name}).':
        'La synchronisation avec Outlook a échoué ({name}).',
    'Outlook sync is off':
        'La synchronisation avec Outlook est désactivée',
    'Outlook sync is off. Turn it on in the tray menu to see reminders in your Outlook calendar.':
        "La synchronisation avec Outlook est désactivée. Activez-la dans le menu de l'icône pour voir les rappels dans votre agenda Outlook.",
    "Outlook sync is off. Turn it on with 'Outlook settings…' below.":
        "La synchronisation avec Outlook est désactivée. Activez-la avec « Réglages d'Outlook… » ci-dessous.",
    'Outlook sync needs Windows with classic Outlook installed.':
        'La synchronisation avec Outlook nécessite Windows avec Outlook classique installé.',
    "Outlook was busy or didn't answer. It will try again in a few minutes.":
        "Outlook était occupé ou n'a pas répondu. Nouvel essai dans quelques minutes.",
    'Outlook.com / Microsoft 365':
        'Outlook.com / Microsoft 365',
    'Outlook.com / Microsoft 365 (also the new Outlook)':
        'Outlook.com / Microsoft 365 (aussi le nouvel Outlook)',
    'Paste':
        'Coller',
    "Pick the Google Takeout zip, or the unzipped 'Keep' folder.\n\nUnderlay Notes only reads these files. It never connects to your Google account.":
        'Choisissez le zip Google Takeout, ou le dossier « Keep » décompressé.\n\nUnderlay Notes lit seulement ces fichiers. Il ne se connecte jamais à votre compte Google.',
    'Pick up on the way home:':
        'À prendre en rentrant :',
    'Picking a style loads its recommended settings. Everything below stays adjustable.':
        'Choisir un style charge ses réglages recommandés. Tout ce qui suit reste modifiable.',
    'Pink':
        'Rose',
    'Pinned':
        'Épinglée',
    'Play':
        'Écouter',
    'Press Windows key + D to see all notes':
        'Appuyez sur Windows + D pour voir toutes les notes',
    'Preview note colour':
        "Couleur de la note dans l'aperçu",
    'Preview wallpaper':
        "Fond d'écran de l'aperçu",
    'Previous match (Shift+Enter)':
        'Résultat précédent (Maj+Entrée)',
    'Proton or another calendar link':
        "Proton ou un autre lien d'agenda",
    'Proton or another calendar link (view only)':
        "Proton ou un autre lien d'agenda (lecture seule)",
    'Purple':
        'Violet',
    'Put a few example notes on the desktop to get started':
        "Mettre quelques notes d'exemple sur le bureau pour commencer",
    'Put new Google appointments on the desktop\n(otherwise: All notes)':
        'Mettre les nouveaux rendez-vous Google sur le bureau\n(sinon : Toutes les notes)',
    'Put new Outlook appointments on the desktop\n(otherwise: All notes)':
        'Mettre les nouveaux rendez-vous Outlook sur le bureau\n(sinon : Toutes les notes)',
    'Put new appointments on the desktop\n(otherwise: All notes)':
        'Mettre les nouveaux rendez-vous sur le bureau\n(sinon : Toutes les notes)',
    'Put on desktop':
        'Mettre sur le bureau',
    'Quit':
        'Quitter',
    'Reading your Keep export…':
        'Lecture de votre export Keep…',
    'Red':
        'Rouge',
    'Remind me…':
        'Me le rappeler…',
    'Reminder':
        'Rappel',
    'Reminder: {title}':
        'Rappel : {title}',
    'Reminders made here stay in Underlay Notes: a calendar link can only be read.':
        "Les rappels créés ici restent dans Underlay Notes : un lien d'agenda peut seulement être lu.",
    'Reminder…':
        'Rappel…',
    'Remove item':
        "Retirer l'élément",
    'Remove reminder':
        'Retirer le rappel',
    'Repeat':
        'Répéter',
    'Reset to defaults':
        'Rétablir les réglages par défaut',
    'Restart Underlay Notes now to switch the language?':
        'Redémarrer Underlay Notes maintenant pour changer de langue ?',
    'Restore backup':
        'Restaurer une sauvegarde',
    'Restore backup…':
        'Restaurer une sauvegarde…',
    'Restore this backup?\n\n{file}\nMade on {when}, with {n} notes.\n\nYour current {m} notes are replaced by the ones in the backup. A backup of your current notes is made first, so you can go back.':
        "Restaurer cette sauvegarde ?\n\n{file}\nFaite le {when}, avec {n} notes.\n\nVos {m} notes actuelles sont remplacées par celles de la sauvegarde. Une sauvegarde de vos notes actuelles est faite d'abord, pour pouvoir revenir en arrière.",
    'Right-click the yellow icon next to the clock for all your notes, the look of the notes, calendar sync and backups.':
        "Clic droit sur l'icône jaune près de l'horloge pour toutes vos notes, l'apparence des notes, la synchronisation de l'agenda et les sauvegardes.",
    'Rounded corners':
        'Coins arrondis',
    'Save':
        'Enregistrer',
    'Saving notes failed because {reason}. Retrying every 10 seconds.':
        "L'enregistrement des notes a échoué parce que {reason}. Nouvel essai toutes les 10 secondes.",
    'Search in note':
        'Chercher dans la note',
    'Search notes':
        'Chercher dans les notes',
    'Searching…':
        'Recherche…',
    'Set a reminder with the clock':
        'Mettez un rappel avec le réveil',
    'Shape':
        'Forme',
    'Show a notification when a new story arrives':
        'Afficher une notification quand une nouvelle histoire arrive',
    'Show a popup on the screen':
        "Afficher une fenêtre à l'écran",
    'Show buttons only when the mouse is over the note':
        'Afficher les boutons seulement quand la souris est sur la note',
    'Show the Underlay Notes popup for Google appointments':
        "Afficher la fenêtre d'Underlay Notes pour les rendez-vous Google",
    'Show the Underlay Notes popup for Outlook appointments':
        "Afficher la fenêtre d'Underlay Notes pour les rendez-vous Outlook",
    'Show the Underlay Notes popup for these appointments':
        "Afficher la fenêtre d'Underlay Notes pour ces rendez-vous",
    'Show the story':
        "Afficher l'histoire",
    'Sign in with Google':
        'Se connecter avec Google',
    'Sign in with Microsoft':
        'Se connecter avec Microsoft',
    'Sign out':
        'Se déconnecter',
    'Sign out of Google? Notes stay as they are; syncing stops.':
        "Se déconnecter de Google ? Les notes restent telles quelles ; la synchronisation s'arrête.",
    'Sign out of Microsoft? Notes stay as they are; syncing stops.':
        "Se déconnecter de Microsoft ? Les notes restent telles quelles ; la synchronisation s'arrête.",
    'Sign-in cancelled.':
        'Connexion annulée.',
    "Sign-in didn't work":
        "La connexion n'a pas fonctionné",
    'Sign-in took too long. Try again.':
        'La connexion a pris trop de temps. Réessayez.',
    'Signed in':
        'Connecté',
    'Size':
        'Taille',
    'Skip this version':
        'Ignorer cette version',
    'Skipped: {list}.':
        'Ignorés : {list}.',
    'Snap distance':
        "Distance d'aimantation",
    'Snap to other notes and screen edges':
        "S'aimanter aux autres notes et aux bords de l'écran",
    'Snapping':
        'Aimantation',
    'Snooze':
        'Répéter plus tard',
    'Soft chime':
        'Carillon doux',
    'Soft shadow':
        'Ombre douce',
    'Sound':
        'Son',
    'Sounds (*.wav)':
        'Sons (*.wav)',
    'Space between notes':
        'Espace entre les notes',
    'Start':
        'Commencer',
    'Start with Windows':
        'Démarrer avec Windows',
    'Start {app} with Windows':
        'Démarrer {app} avec Windows',
    'Step {i} of {n}':
        'Étape {i} sur {n}',
    'Sticky notes for your desktop. They sit behind your windows, right on the wallpaper, so they never get in the way of your work.':
        "Des notes autocollantes pour votre bureau. Elles se placent derrière vos fenêtres, directement sur le fond d'écran : elles ne gênent jamais votre travail.",
    'Stop':
        'Arrêter',
    "Your notes have a new look: Lamplight. Rather have the old one? Choose Appearance in the tray menu, then 'Put my old look back'.":
        "Vos notes ont un nouveau style : Lumière de lampe. Vous préférez l'ancien ? Choisissez Apparence dans le menu de l'icône près de l'horloge, puis « Remettre mon ancien style ».",
    'Put my old look back':
        'Remettre mon ancien style',
    'Lamplight':
        'Lumière de lampe',
    '{done} of {n}':
        '{done} sur {n}',
    'Stripe on the left':
        'Bande à gauche',
    'Stripe width':
        'Largeur de la bande',
    'Style':
        'Style',
    'Sync now':
        'Synchroniser maintenant',
    'Sync reminders with my Google Calendar':
        'Synchroniser les rappels avec mon Google Agenda',
    'Sync reminders with my Microsoft calendar':
        'Synchroniser les rappels avec mon agenda Microsoft',
    'Sync reminders with my Outlook calendar':
        'Synchroniser les rappels avec mon agenda Outlook',
    'Sync with Google Calendar':
        'Synchroniser avec Google Agenda',
    'Sync with Outlook':
        'Synchroniser avec Outlook',
    'Sync with {calendar}':
        'Synchroniser avec {calendar}',
    'Sync with {calendar} instead?\n\n{app} restarts to switch. Notes that came from the other calendar stay as they are, and switching back later picks up where it left off.':
        "Synchroniser plutôt avec {calendar} ?\n\n{app} redémarre pour changer. Les notes venant de l'autre agenda restent telles quelles, et revenir plus tard reprend là où c'en était.",
    "Syncing with Google Calendar didn't work.":
        "La synchronisation avec Google Agenda n'a pas fonctionné.",
    'Syncing with Google Calendar…':
        'Synchronisation avec Google Agenda…',
    "Syncing with Outlook didn't work.":
        "La synchronisation avec Outlook n'a pas fonctionné.",
    'Syncing with Outlook…':
        'Synchronisation avec Outlook…',
    "Syncing with {calendar} didn't work.":
        "La synchronisation avec {calendar} n'a pas fonctionné.",
    'Syncing with {calendar}…':
        'Synchronisation avec {calendar}…',
    'Syncing…':
        'Synchronisation…',
    'System font':
        'Police du système',
    'Take a note…':
        'Prendre une note…',
    'Teal':
        'Bleu-vert',
    'Text':
        'Texte',
    'Text colour':
        'Couleur du texte',
    'That calendar is too big to read.':
        'Cet agenda est trop grand pour être lu.',
    "That client is of the type 'Web application'. Make one of the type 'Desktop app' instead (see the steps in the README).":
        'Ce client est de type « Web application ». Créez-en un de type « Desktop app » à la place (voir les étapes dans le README).',
    "That file couldn't be read.":
        "Ce fichier n'a pas pu être lu.",
    "That file isn't the client file from Google Cloud Console.":
        "Ce fichier n'est pas le fichier client de Google Cloud Console.",
    "That isn't a WAV sound file Windows can play.":
        "Ce n'est pas un fichier son WAV que Windows peut lire.",
    "That isn't a calendar link. It should start with https:// or webcal://.":
        "Ce n'est pas un lien d'agenda. Il doit commencer par https:// ou webcal://.",
    "That isn't a calendar link: it contains spaces.":
        "Ce n'est pas un lien d'agenda : il contient des espaces.",
    "That link doesn't lead to a calendar file. Use the link meant for other calendar apps (iCal / .ics).":
        "Ce lien ne mène pas à un fichier d'agenda. Utilisez le lien prévu pour les autres applications d'agenda (iCal / .ics).",
    'That link is too long to be a calendar link.':
        "Ce lien est trop long pour être un lien d'agenda.",
    'That sound file is too large (max 10 MB).':
        'Ce fichier son est trop gros (10 Mo au plus).',
    "The Google Calendar API isn't switched on in your Google Cloud project. Enable it there (see the README) and sync again.":
        "L'API Google Calendar n'est pas activée dans votre projet Google Cloud. Activez-la là-bas (voir le README) et synchronisez à nouveau.",
    'The backup could not be made.\n\n{error}\n\nYour notes themselves are fine.':
        "La sauvegarde n'a pas pu être faite.\n\n{error}\n\nVos notes elles-mêmes sont intactes.",
    'The backup did not check out, so nothing was written.':
        "La sauvegarde n'a pas passé la vérification, donc rien n'a été écrit.",
    'The backup is damaged.':
        'La sauvegarde est endommagée.',
    'The backup is incomplete.':
        'La sauvegarde est incomplète.',
    "The calendar couldn't be read ({error}).":
        "L'agenda n'a pas pu être lu ({error}).",
    'The calendar link answered with an error ({code}). It tries again later.':
        "Le lien d'agenda a répondu par une erreur ({code}). Nouvel essai plus tard.",
    "The calendar link didn't answer. Check the internet connection; it tries again in a few minutes.":
        "Le lien d'agenda n'a pas répondu. Vérifiez la connexion internet ; nouvel essai dans quelques minutes.",
    "The calendar link doesn't work any more (it may have been switched off or replaced). Copy the link again and paste it in the settings.":
        "Le lien d'agenda ne fonctionne plus (il a peut-être été désactivé ou remplacé). Copiez à nouveau le lien et collez-le dans les réglages.",
    'The chosen calendar has no appointments in the coming {n} days, but these calendars do:':
        "L'agenda choisi n'a aucun rendez-vous dans les {n} prochains jours, mais ces agendas en ont :",
    'The chosen calendar has no appointments in the coming {n} days, but these calendars do:\n\n{list}\n\nChoose them in Outlook settings.':
        "L'agenda choisi n'a aucun rendez-vous dans les {n} prochains jours, mais ces agendas en ont :\n\n{list}\n\nChoisissez-les dans les réglages d'Outlook.",
    'The chosen calendars have no appointments in the coming {n} days, but these calendars do:\n\n{list}\n\nChoose them in Google Calendar settings.':
        "Les agendas choisis n'ont aucun rendez-vous dans les {n} prochains jours, mais ces agendas en ont :\n\n{list}\n\nChoisissez-les dans les réglages de Google Agenda.",
    'The chosen calendars have no appointments in the coming {n} days, but these calendars do:\n\n{list}\n\nChoose them in the calendar settings.':
        "Les agendas choisis n'ont aucun rendez-vous dans les {n} prochains jours, mais ces agendas en ont :\n\n{list}\n\nChoisissez-les dans les réglages de l'agenda.",
    'The chosen file or folder does not exist.':
        "Le fichier ou dossier choisi n'existe pas.",
    "The download doesn't match the release's checksum, so it wasn't used. Try again later.":
        "Le téléchargement ne correspond pas au code de contrôle de la version, il n'a donc pas été utilisé. Réessayez plus tard.",
    'The download failed ({error}).':
        'Le téléchargement a échoué ({error}).',
    'The download is far bigger than an installer can be, so it was stopped.':
        "Le téléchargement est bien plus gros qu'un programme d'installation ne peut l'être, il a donc été arrêté.",
    'The download was sent somewhere unexpected, so it was stopped.':
        'Le téléchargement a été envoyé vers une adresse inattendue, il a donc été arrêté.',
    "The downloaded installer isn't properly signed, so it wasn't used.":
        "Le programme d'installation téléchargé n'est pas correctement signé, il n'a donc pas été utilisé.",
    "The export has {n} archived note(s).\n\nImport them too? They go into 'All notes', not onto the desktop.":
        "L'export contient {n} note(s) archivée(s).\n\nLes importer aussi ? Elles vont dans « Toutes les notes », pas sur le bureau.",
    'The export is larger than this app accepts (3 GB).':
        "L'export est plus gros que ce que cette application accepte (3 Go).",
    'The file could not be read.':
        "Le fichier n'a pas pu être lu.",
    'The file on disk did not match what was written.':
        'Le fichier sur le disque ne correspond pas à ce qui a été écrit.',
    'The folder contains too many files.':
        'Le dossier contient trop de fichiers.',
    'The folder {folder} does not exist.':
        "Le dossier {folder} n'existe pas.",
    "The installer couldn't be started ({error}).":
        "Le programme d'installation n'a pas pu démarrer ({error}).",
    'The notes file is damaged and no readable backup was found.':
        "Le fichier des notes est endommagé et aucune sauvegarde lisible n'a été trouvée.",
    "The release's checksum file couldn't be read.":
        "Le fichier de contrôle de la version n'a pas pu être lu.",
    'The report is copied. Paste it into a message (Ctrl+V) and send it.':
        'Le rapport est copié. Collez-le dans un message (Ctrl+V) et envoyez-le.',
    'The times must go from morning to afternoon to evening.':
        "Les heures doivent aller du matin à l'après-midi puis au soir.",
    'The zip contains too many files.':
        'Le zip contient trop de fichiers.',
    'Theme':
        'Thème',
    'Thin border':
        'Bordure fine',
    'Things to try':
        'Choses à essayer',
    "This backup can't be restored.\n\n{error}":
        'Cette sauvegarde ne peut pas être restaurée.\n\n{error}',
    'This backup was made by a newer Underlay Notes. Update Underlay Notes first.':
        "Cette sauvegarde a été faite par une version plus récente d'Underlay Notes. Mettez d'abord Underlay Notes à jour.",
    'This evening 20:00':
        'Ce soir 20:00',
    'This file is not a readable zip file.':
        "Ce fichier n'est pas un fichier zip lisible.",
    "This folder can't be opened.":
        'Ce dossier ne peut pas être ouvert.',
    'This is linked to an appointment in your Google Calendar.\n\nDelete the appointment in Google Calendar too?':
        'Ceci est lié à un rendez-vous de votre Google Agenda.\n\nSupprimer aussi le rendez-vous dans Google Agenda ?',
    'This is linked to an appointment in your Outlook calendar.\n\nDelete the appointment in Outlook too?':
        'Ceci est lié à un rendez-vous de votre agenda Outlook.\n\nSupprimer aussi le rendez-vous dans Outlook ?',
    'This is linked to an appointment in your {calendar} calendar.\n\nDelete the appointment there too?':
        'Ceci est lié à un rendez-vous de votre agenda {calendar}.\n\nSupprimer aussi le rendez-vous là-bas ?',
    'This is not a readable XML file.':
        "Ce n'est pas un fichier XML lisible.",
    'This is not an Underlay Notes backup.':
        "Ce n'est pas une sauvegarde d'Underlay Notes.",
    'This note lives on your desktop, under your windows.\n\nType anywhere in it. Drag the top bar to move it, the corner to resize it.\n\nRight-click the yellow icon next to the clock for everything else.':
        "Cette note vit sur votre bureau, sous vos fenêtres.\n\nÉcrivez n'importe où dedans. Faites glisser la barre du haut pour la déplacer, le coin pour la redimensionner.\n\nClic droit sur l'icône jaune près de l'horloge pour tout le reste.",
    'This release has no installer to download. Use the release page instead.':
        "Cette version n'a pas de programme d'installation à télécharger. Utilisez plutôt la page de la version.",
    'This reminder comes from your calendar link. Changes made here stay here.':
        "Ce rappel vient de votre lien d'agenda. Les changements faits ici restent ici.",
    'This reminder is linked to your {calendar} calendar. Changes go there at the next sync.':
        'Ce rappel est lié à votre agenda {calendar}. Les changements y partent à la prochaine synchronisation.',
    'This reminder is {src}. Changes go to Google at the next sync.':
        'Ce rappel est {src}. Les changements partent vers Google à la prochaine synchronisation.',
    'This reminder is {src}. Changes go to Outlook at the next sync.':
        'Ce rappel est {src}. Les changements partent vers Outlook à la prochaine synchronisation.',
    'This reminder will be added to your Google Calendar at the next sync.':
        'Ce rappel sera ajouté à votre Google Agenda à la prochaine synchronisation.',
    'This reminder will be added to your Outlook calendar at the next sync.':
        'Ce rappel sera ajouté à votre agenda Outlook à la prochaine synchronisation.',
    'This reminder will be added to your {calendar} calendar at the next sync.':
        'Ce rappel sera ajouté à votre agenda {calendar} à la prochaine synchronisation.',
    'Three beeps':
        'Trois bips',
    'Tick a note to put it on the desktop, untick to hide it. Double-click to bring it forward.':
        'Cochez une note pour la mettre sur le bureau, décochez-la pour la masquer. Double-cliquez pour la mettre devant.',
    'Tick this list off':
        'Cochez toute cette liste',
    'Times and notification…':
        'Heures et notification…',
    'Tinted background':
        'Fond teinté',
    'Title':
        'Titre',
    'Title bar':
        'Barre de titre',
    'Today':
        "Aujourd'hui",
    'Tomorrow':
        'Demain',
    'Tomorrow 9:00':
        'Demain 9:00',
    'Tomorrow, same time':
        'Demain, même heure',
    'Transparency':
        'Transparence',
    'Turn into checklist':
        'Transformer en liste à cocher',
    'Turn into plain text':
        'Transformer en texte simple',
    'Type here. Drag the top bar to move, the corner to resize.\n\nUse ⋯ on a note for colours and reminders. Right-click the tray icon for all notes, appearance, Outlook sync and importing your Google Keep export.':
        "Écrivez ici. Faites glisser la barre du haut pour déplacer, le coin pour redimensionner.\n\nUtilisez ⋯ sur une note pour les couleurs et les rappels. Clic droit sur l'icône près de l'horloge pour toutes les notes, l'apparence, la synchronisation avec Outlook et l'importation de votre export Google Keep.",
    'Type straight into a note. Drag the top bar to move it, and the bottom-right corner to make it bigger.':
        "Écrivez directement dans une note. Faites glisser la barre du haut pour la déplacer, et le coin en bas à droite pour l'agrandir.",
    'Underlay Notes backups (*.xml)':
        "Sauvegardes d'Underlay Notes (*.xml)",
    "Underlay Notes doesn't have permission for your calendar. Sign in again and allow access on Microsoft's page.":
        "Underlay Notes n'a pas l'autorisation d'accéder à votre agenda. Reconnectez-vous et autorisez l'accès sur la page de Microsoft.",
    "Underlay Notes doesn't have permission for your calendar. Sign in again and tick every box on Google's page.":
        "Underlay Notes n'a pas l'autorisation d'accéder à votre agenda. Reconnectez-vous et cochez toutes les cases sur la page de Google.",
    'Underlay Notes is signed in':
        'Underlay Notes est connecté',
    'Underlay Notes syncs with classic Outlook (the Office program) on this PC. It talks to Outlook directly and never goes online itself; Outlook keeps syncing with your account as usual.':
        "Underlay Notes se synchronise avec Outlook classique (le programme Office) sur ce PC. Il parle directement à Outlook et ne va jamais lui-même sur internet ; Outlook continue de se synchroniser avec votre compte comme d'habitude.",
    'Underlay Notes syncs your reminders with Google Calendar: appointments come in as notes, and reminders you make here go into your calendar. It connects only to Google, and only while this sync is on.':
        "Underlay Notes synchronise vos rappels avec Google Agenda : les rendez-vous arrivent sous forme de notes, et les rappels que vous créez ici vont dans votre agenda. Il ne se connecte qu'à Google, et seulement tant que cette synchronisation est activée.",
    'Underlay Notes syncs your reminders with your Outlook.com or Microsoft 365 calendar (also the one in the new Outlook): appointments come in as notes, and reminders you make here go into your calendar. It connects only to Microsoft, and only while this sync is on.':
        "Underlay Notes synchronise vos rappels avec votre agenda Outlook.com ou Microsoft 365 (aussi celui du nouvel Outlook) : les rendez-vous arrivent sous forme de notes, et les rappels que vous créez ici vont dans votre agenda. Il ne se connecte qu'à Microsoft, et seulement tant que cette synchronisation est activée.",
    'Underlay Notes: all notes':
        'Underlay Notes : toutes les notes',
    'Underlay Notes: appearance':
        'Underlay Notes : apparence',
    'Unreadable files:':
        'Fichiers illisibles :',
    'Unzipped Keep folder':
        'Dossier Keep décompressé',
    'Upcoming reminders':
        'Rappels à venir',
    'Update cancelled.':
        'Mise à jour annulée.',
    'Update now':
        'Mettre à jour maintenant',
    'Update to {version}…':
        'Mettre à jour vers {version}…',
    'Updates':
        'Mises à jour',
    'Use a normal WAV file of at most 90 seconds.':
        'Utilisez un fichier WAV normal de 90 secondes au plus.',
    'Version {v}':
        'Version {v}',
    'Volume':
        'Volume',
    'Waiting for you in the browser…':
        'En attente de vous dans le navigateur…',
    'Wallpaper':
        "Fond d'écran",
    'Welcome to Underlay Notes':
        'Bienvenue dans Underlay Notes',
    'Welcome to {app}':
        'Bienvenue dans {app}',
    'When':
        'Quand',
    'Where do I find it?':
        'Où le trouver ?',
    'While you drag or resize a note, it jumps into line with nearby notes and the screen edges once it comes within the snap distance. Hold Alt to place it freely.':
        "Quand vous déplacez ou redimensionnez une note, elle s'aligne sur les notes voisines et les bords de l'écran dès qu'elle arrive à la distance d'aimantation. Maintenez Alt pour la placer librement.",
    'White':
        'Blanc',
    'Whole note':
        'Note entière',
    'Windows accent colour':
        "Couleur d'accentuation de Windows",
    'With a reminder':
        'Avec un rappel',
    'With blur on, Windows 11 rounds the corners itself (small or normal).':
        'Avec le flou activé, Windows 11 arrondit lui-même les coins (petits ou normaux).',
    'Yellow':
        'Jaune',
    'You can close this tab and go back to Underlay Notes.':
        'Vous pouvez fermer cet onglet et retourner dans Underlay Notes.',
    "You didn't allow access on Google's page, so nothing was connected.":
        "Vous n'avez pas autorisé l'accès sur la page de Google, donc rien n'a été connecté.",
    "You didn't allow access on Microsoft's page, so nothing was connected.":
        "Vous n'avez pas autorisé l'accès sur la page de Microsoft, donc rien n'a été connecté.",
    'You have the newest version ({version}).':
        'Vous avez la version la plus récente ({version}).',
    'You sign in or paste the link right after this setup. Notes stay on this PC; only appointments and reminders are synced.':
        'Juste après ces étapes, vous vous connectez ou collez le lien. Les notes restent sur ce PC ; seuls les rendez-vous et les rappels sont synchronisés.',
    'Your notes could not be copied over from Keep Engine ({error}). Nothing was changed: Keep Engine still has all your notes.':
        "Vos notes n'ont pas pu être copiées depuis Keep Engine ({error}). Rien n'a été modifié : Keep Engine a toujours toutes vos notes.",
    'Your notes live on the desktop, under your windows, like notes on a real desk. Press Windows key + D to see them all at once.':
        "Vos notes vivent sur le bureau, sous vos fenêtres, comme des notes sur un vrai bureau. Appuyez sur Windows + D pour les voir toutes d'un coup.",
    'Zip files (*.zip)':
        'Fichiers zip (*.zip)',
    'all day':
        'toute la journée',
    'archived':
        'archivée',
    'encrypted with Windows DPAPI (only your Windows account can read them)':
        'chiffrées avec Windows DPAPI (seul votre compte Windows peut les lire)',
    'file too large':
        'fichier trop gros',
    'from Google Calendar':
        'issu de Google Agenda',
    'from Outlook':
        "issu d'Outlook",
    'home':
        'maison',
    'main calendar':
        'agenda principal',
    'not valid JSON':
        'JSON non valide',
    'pinned':
        'épinglée',
    'read-only':
        'lecture seule',
    'snoozed until {t}':
        "reporté jusqu'à {t}",
    'synced with Google Calendar':
        'synchronisé avec Google Agenda',
    'synced with Outlook':
        'synchronisé avec Outlook',
    'the disk is full':
        'le disque est plein',
    'the file could not be written':
        "le fichier n'a pas pu être écrit",
    'unreadable HTML':
        'HTML illisible',
    '{app} is already running (see the tray icon).':
        "{app} est déjà ouvert (voir l'icône près de l'horloge).",
    '{app} {version}\n\nNo account needed and no telemetry. Your notes stay on this PC. It only goes online for what you switch on: calendar sync with Google or Microsoft, a calendar link, and looking for updates (GitHub). Classic Outlook sync talks only to the Outlook program on this PC.\nNotes are {enc}.\n\nData folder:\n{folder}':
        "{app} {version}\n\nAucun compte nécessaire et aucune télémétrie. Vos notes restent sur ce PC. L'application ne se connecte que pour ce que vous activez : la synchronisation de l'agenda avec Google ou Microsoft, un lien d'agenda, et la recherche de mises à jour (GitHub). La synchronisation avec Outlook classique parle uniquement au programme Outlook de ce PC.\nLes notes sont {enc}.\n\nDossier des données :\n{folder}",
    '{app} {version} is available. Right-click the yellow icon next to the clock and choose Update.':
        "{app} {version} est disponible. Clic droit sur l'icône jaune près de l'horloge, puis Mettre à jour.",
    '{app} {version} is available. You have {current}.':
        '{app} {version} est disponible. Vous avez la {current}.',
    '{calendar} appointments':
        'Rendez-vous de {calendar}',
    '{calendar} sync done: {new} new, {upd} updated, {out} sent.':
        '{calendar} synchronisé : {new} nouveaux, {upd} mis à jour, {out} envoyés.',
    '{calendar} sync done: {new} new, {upd} updated.':
        '{calendar} synchronisé : {new} nouveaux, {upd} mis à jour.',
    '{calendar} sync is off':
        'La synchronisation avec {calendar} est désactivée',
    '{calendar} sync is off. Turn it on in the tray menu under Calendar sync.':
        "La synchronisation avec {calendar} est désactivée. Activez-la dans le menu de l'icône, sous Synchroniser l'agenda.",
    "{calendar} sync is off. Turn it on with 'Calendar settings…' below.":
        "La synchronisation avec {calendar} est désactivée. Activez-la avec « Réglages de l'agenda… » ci-dessous.",
    "{error}\n\nNothing was changed. Your notes file is here:\n{path}\n\nBackups are in the 'backups' folder next to it.":
        "{error}\n\nRien n'a été modifié. Votre fichier de notes est ici :\n{path}\n\nLes sauvegardes sont dans le dossier « backups » à côté.",
    '{name} ({store}): {n} appointment(s) coming up, {total} in total':
        '{name} ({store}) : {n} rendez-vous à venir, {total} au total',
    '{name}: {n} appointment(s) coming up':
        '{name} : {n} rendez-vous à venir',
    '{n} already imported earlier':
        '{n} déjà importée(s) avant',
    '{n} archived (you chose not to import them)':
        '{n} archivée(s) (vous avez choisi de ne pas les importer)',
    '{n} day(s) before':
        '{n} jour(s) avant',
    '{n} days ahead':
        "{n} jours à l'avance",
    '{n} hour(s) before':
        '{n} heure(s) avant',
    '{n} in the Keep trash':
        '{n} dans la corbeille de Keep',
    '{n} minutes before':
        '{n} minutes avant',
    "{n} more pinned note(s) didn't fit on the screen; they are in All notes.":
        "{n} autre(s) note(s) épinglée(s) ne tenai(en)t pas à l'écran ; elles sont dans Toutes les notes.",
    '{n} notes':
        '{n} notes',
    '{n} of these are linked to appointments in your Google Calendar.\n\nDelete those appointments in Google Calendar too?':
        '{n} de ces notes sont liées à des rendez-vous de votre Google Agenda.\n\nSupprimer aussi ces rendez-vous dans Google Agenda ?',
    '{n} of these are linked to appointments in your Outlook calendar.\n\nDelete those appointments in Outlook too?':
        '{n} de ces notes sont liées à des rendez-vous de votre agenda Outlook.\n\nSupprimer aussi ces rendez-vous dans Outlook ?',
    '{n} of these are linked to appointments in your {calendar} calendar.\n\nDelete those appointments there too?':
        '{n} de ces notes sont liées à des rendez-vous de votre agenda {calendar}.\n\nSupprimer aussi ces rendez-vous là-bas ?',
    '{n} shown':
        '{n} affichée(s)',
    '{n} unreadable':
        '{n} illisible(s)',
    '{total} notes, {on} on the desktop':
        '{total} notes, dont {on} sur le bureau',
}
