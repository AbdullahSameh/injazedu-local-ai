<?php

namespace App\Support;

use App\Models\Tenant;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;

/**
 * What an organisation has to look at on its channels (CM-M2 FR-1551, specs/023 contracts/channels-panel.md R4): the banner on
 * Channels, and the red number in the menu. The worker finds every one of these facts, and here each gets its sentence.
 *
 * The menu is on every page, so all of it is one query, read once per request. Of a platform app an organisation is told that
 * its own account suffers, and nothing about the app's secret or load (022 R7): that is the super admin's, on System health.
 */
final class ChannelWarnings
{
    /** In the order of the banner. */
    public const SENTENCES = [
        'account_blocked' => 'WhatsApp has blocked ":account": :reason',
        'number_blocked' => 'WhatsApp has blocked the number ":number".',
        'not_listed' => 'Meta does not deliver messages of ":account" to us any more.',
        'app_secret' => 'Meta does not accept the app secret of ":app". Copy it again from Meta: App settings › Basic.',
        'token_ends' => 'The access token :token ends :time. Renewing it has not worked yet.',
        'token_ended' => 'The access token :token has ended. Enter a new one.',
        'payment' => 'WhatsApp wants a payment method for ":account".',
        'over_limit' => 'The app ":app" gets more messages than allowed. They come later.',
    ];

    /** Accounts count while they are connected and in use, and their connections until they end. */
    private const QUERY = <<<'SQL'
        WITH used AS MATERIALIZED (
            SELECT c.app_id, c.token_id, c.for_sending, w.id AS account_id, w.name, w.confirmed_by IS NOT NULL AND w.suspended_at IS NULL AS counts,
                   a.enabled AS app_on, s.blocked_reason, s.payment_needed_since, s.subscribed_at, s.code IS NOT NULL AND NOT s.subscribed AS not_listed
            FROM whatsapp_connections c
            JOIN whatsapp_accounts w ON w.tenant_id = c.tenant_id AND w.id = c.whatsapp_account_id
            JOIN meta_apps a ON a.id = c.app_id
            LEFT JOIN meta_connection_state s ON s.tenant_id = c.tenant_id AND s.connection_id = c.id
            WHERE c.tenant_id = :t1 AND c.ended_at IS NULL
        ), tokens AS (
            SELECT v.fingerprint, k.expires_at FROM channel_tokens k
            JOIN vault_secrets v ON v.tenant_id = k.tenant_id AND v.id = k.checked_secret_id AND v.ended_at IS NULL
            WHERE k.tenant_id = :t2 AND k.expires_at <= now() + make_interval(days => :days) AND k.id IN (SELECT token_id FROM used)
        ), own_apps AS (
            SELECT id, name FROM meta_apps WHERE owner_tenant_id = :t3 AND enabled
        )
        SELECT 'account_blocked' AS kind, name, blocked_reason AS reason, NULL::timestamptz AS at FROM used
        WHERE counts AND for_sending AND app_on AND blocked_reason IS NOT NULL
        UNION ALL
        SELECT 'number_blocked', n.display_name, NULL, NULL FROM channel_readiness r
        JOIN channel_accounts n ON n.tenant_id = r.tenant_id AND n.id = r.channel_account_id AND n.status <> 'disconnected'
        WHERE r.tenant_id = :t4 AND r.number_blocked AND r.number_confirmed AND r.account_in_use
        UNION ALL
        -- During a move one of two apps is enough, and of one that nobody has asked about we know nothing.
        SELECT 'not_listed', min(name), NULL, NULL FROM used WHERE counts
        GROUP BY account_id HAVING coalesce(bool_and(not_listed), false) AND count(subscribed_at) > 0
        UNION ALL
        SELECT 'app_secret', a.name, NULL, NULL FROM own_apps a
        WHERE EXISTS (SELECT FROM doubted_app_secrets d WHERE d.app_id = a.id)
           OR EXISTS (SELECT FROM used u WHERE u.app_id = a.id AND u.blocked_reason = 'wrong_app_secret')
        UNION ALL
        SELECT CASE WHEN expires_at > now() THEN 'token_ends' ELSE 'token_ended' END, fingerprint, NULL, expires_at FROM tokens
        UNION ALL
        SELECT 'payment', name, NULL, NULL FROM used WHERE counts AND for_sending AND payment_needed_since IS NOT NULL
        UNION ALL
        SELECT 'over_limit', a.name, NULL, NULL FROM own_apps a JOIN meta_app_load l ON l.app_id = a.id
        WHERE l.over_since IS NOT NULL AND l.checked_at > now() - interval '5 minutes'
        SQL;

    /** @return list<string> one sentence each, in the order above and by name */
    public static function of(Tenant $tenant): array
    {
        return array_map(self::sentence(...), self::found($tenant));
    }

    public static function count(Tenant $tenant): int
    {
        return count(self::found($tenant));
    }

    /** @return list<object> */
    private static function found(Tenant $tenant): array
    {
        $bag = request()->attributes;
        $key = "channel_warnings.{$tenant->getKey()}";
        if (! $bag->has($key)) {
            $id = $tenant->getKey();
            $rows = DB::select(self::QUERY, ['t1' => $id, 't2' => $id, 't3' => $id, 't4' => $id, 'days' => ChannelStatus::TOKEN_WARNING_DAYS]);
            $order = array_flip(array_keys(self::SENTENCES));
            usort($rows, fn (object $a, object $b): int => [$order[$a->kind], $a->name] <=> [$order[$b->kind], $b->name]);
            $bag->set($key, $rows);
        }

        return $bag->get($key);
    }

    private static function sentence(object $found): string
    {
        $name = AuditNames::isolated($found->name);

        return __(self::SENTENCES[$found->kind], [
            'account' => $name, 'number' => $name, 'app' => $name, 'token' => $name,
            'reason' => $found->reason === null ? '' : MetaWords::reason($found->reason),
            'time' => $found->at === null ? '' : Carbon::parse($found->at)->diffForHumans(),
        ]);
    }
}
