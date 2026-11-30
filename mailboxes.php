<?php
/**
 * Lists the mailboxes of the logged-in DirectAdmin user. The request is made
 * with the user's own panel session, so DirectAdmin only ever returns what
 * this user may see. Nothing is written and no password is involved.
 */

/** GET request to the local DirectAdmin API. Returns the decoded list or null. */
function radicale_da_list(string $command, array $query): ?array
{
    $session = (string)getenv('SESSION_ID');
    $key     = (string)getenv('SESSION_KEY');
    if ($session === '' || $key === '' || !function_exists('curl_init')) {
        return null;
    }

    $scheme = getenv('SSL') === '0' ? 'http' : 'https';
    $port   = (int)getenv('SERVER_PORT') ?: 2222;
    $curl   = curl_init("$scheme://127.0.0.1:$port/$command?" . http_build_query($query + array('json' => 'yes')));
    curl_setopt_array($curl, array(
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_TIMEOUT        => 10,
        CURLOPT_COOKIE         => "session=$session; key=$key",
        // The panel certificate is issued for the hostname, not for 127.0.0.1.
        CURLOPT_SSL_VERIFYPEER => false,
        CURLOPT_SSL_VERIFYHOST => 0,
    ));
    $body   = curl_exec($curl);
    $status = (int)curl_getinfo($curl, CURLINFO_HTTP_CODE);

    $data = ($body !== false && $status === 200) ? json_decode($body, true) : null;
    // Errors come back as an object ({"error": ...}), results as a plain list of strings.
    if (!is_array($data) || array_values($data) !== $data || array_filter($data, 'is_string') !== $data) {
        return null;
    }

    return $data;
}

/**
 * Returns all mailbox addresses of the user, sorted by domain and name.
 * null means the list could not be read (as opposed to "no mailboxes").
 */
function radicale_mailboxes(): ?array
{
    $domains = radicale_da_list('CMD_API_SHOW_DOMAINS', array());
    if ($domains === null) {
        return null;
    }
    sort($domains);

    $mailboxes = array();
    foreach ($domains as $domain) {
        $names = radicale_da_list('CMD_API_POP', array('action' => 'list', 'domain' => $domain));
        if ($names === null) {
            return null;
        }
        sort($names);
        foreach ($names as $name) {
            $mailboxes[] = strtolower($name . '@' . $domain);
        }
    }

    return $mailboxes;
}
