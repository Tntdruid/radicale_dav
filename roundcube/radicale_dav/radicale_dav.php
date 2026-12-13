<?php
/**
 * Roundcube plugin: gives mailboxes the caldav_suite calendar, tasks and
 * contacts, connected to their own Radicale account without any setup.
 * Installed by scripts/setup_roundcube.sh, which also writes config.inc.php.
 *
 * caldav_suite is only loaded for the mailboxes that should have it. It logs
 * in with the password of the webmail session, which is never stored. Users
 * cannot point it at another server: the web server would make the requests,
 * from inside the firewall.
 */
class radicale_dav extends rcube_plugin
{
    public $task = '.*';

    /** caldav_suite actions that contact a server other than Radicale. */
    const BLOCKED = array('plugin.caldav-test-connection', 'plugin.caldav-geocode');

    /** Its settings for the connection and for the location search. */
    const BLOCKED_SETTINGS = array('connection', 'geocoding');

    /** Preferences the user may not change. */
    private $forced = array();

    public function init()
    {
        $rc    = rcmail::get_instance();
        $login = (string) ($_SESSION['username'] ?? '');
        if ($login === '' || empty($rc->user->ID)) {
            return;
        }

        $this->load_config();
        $enabled = (array) $rc->config->get('radicale_dav_enabled', array());
        $except  = (array) $rc->config->get('radicale_dav_except', array());
        if (!self::matches($login, $enabled) || self::matches($login, $except)) {
            return;
        }

        $this->forced = array(
            // Straight to Radicale, not through Apache: there the request would
            // carry the server's own IP, and a wrong password could get it banned.
            'caldav_suite_url'        => 'http://127.0.0.1:5232/' . rawurlencode($login) . '/',
            'caldav_suite_username'   => '', // empty = the webmail login
            'caldav_suite_password'   => '',
            'caldav_suite_extra_urls' => '',
        );
        $prefs = $rc->user->get_prefs();
        foreach ($this->forced as $name => $value) {
            if (($prefs[$name] ?? '') !== $value) {
                $rc->user->save_prefs($this->forced);
                break;
            }
        }

        try {
            $this->require_plugin('caldav_suite');
        } catch (\Throwable $e) {
            // Mail must keep working, whatever happens to the calendar.
            rcube::raise_error('radicale_dav: ' . $e->getMessage(), true, false);
            return;
        }

        // Added after caldav_suite's own hooks, so these have the last word.
        $this->add_hook('ready', array($this, 'block_actions'));
        $this->add_hook('preferences_list', array($this, 'hide_settings'));
        $this->add_hook('preferences_save', array($this, 'keep_settings'));
    }

    /** Is the mailbox on the list, by address, by domain or by '*'? */
    public static function matches($login, array $list)
    {
        $login = strtolower($login);
        $at    = strrpos($login, '@');
        if ($at === false) {
            return false; // a system account; Radicale only knows mailboxes
        }
        return (bool) array_intersect(array('*', $login, substr($login, $at + 1)), $list);
    }

    public function block_actions($args)
    {
        if (in_array($args['action'], self::BLOCKED, true)) {
            rcmail::get_instance()->output->send(); // an empty answer; ends the request
            exit;
        }
        return $args;
    }

    public function hide_settings($args)
    {
        if ($args['section'] === 'caldav_suite') {
            $args['blocks'] = array_diff_key($args['blocks'], array_flip(self::BLOCKED_SETTINGS));
        }
        return $args;
    }

    public function keep_settings($args)
    {
        if ($args['section'] === 'caldav_suite') {
            $args['prefs'] = array_merge($args['prefs'], $this->forced);
        }
        return $args;
    }
}
