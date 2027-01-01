<?php

namespace App\Support;

use App\Filament\Resources\Incidents\Support\IncidentDisplay;
use Carbon\CarbonInterface;

/**
 * The words of System health (PF-M3.2, contracts/system-health.md "The words" and "The sentences"). The API decides each
 * part's word and sends codes with numbers (H4); here each code becomes a sentence, and nothing is judged (V8).
 *
 * `HealthSentenceTest` compares these lists with `apps/ai-api/app/application/health_parts.py`, so a part, a code, a queue
 * or a job without a text fails the build. A code from a newer API than this panel is shown as it is.
 */
final class HealthSentence
{
    /** From best to worst (H2). */
    public const STATES = [
        'working' => 'Working',
        'unknown' => 'Unknown',
        'attention' => 'Needs attention',
        'stopped' => 'Stopped',
    ];

    public const COLORS = [
        'working' => 'success',
        'unknown' => 'gray',
        'attention' => 'warning',
        'stopped' => 'danger',
    ];

    /** In the order of the screen (H1). */
    public const PARTS = [
        'database' => 'Database',
        'redis' => 'Redis',
        'worker' => 'Worker',
        'classifier' => 'AI classifier',
        'scheduler' => 'Scheduler',
        'queues' => 'Queues',
        'model' => 'AI model',
        'telegram' => 'Telegram bot',
        'ingress' => 'Webhook address',
        'messaging' => 'Messaging',
        'files' => 'Channel files',
    ];

    public const QUEUES = [
        'default' => 'Main queue',
        'channel_inbound' => 'Incoming messages',
        'channel_outbound' => 'Outgoing messages',
        'channel_media' => 'Channel files',
        'moderation_attention' => 'Question detection',
        'moderation_classify' => 'Classification',
    ];

    public const JOBS = [
        'retention_daily' => 'Daily retention count',
        'label_rounds' => 'Label round check',
        'channel_dispatch' => 'Message dispatch',
        'vault_upkeep' => 'Secret check',
        'channel_upkeep' => 'Channel check',
        'channel_tidy' => 'File clean-up',
    ];

    public const SENTENCES = [
        'check_failed' => 'This part could not be checked.',
        'not_ready' => 'It does not answer, or is not ready.',
        'no_answer' => 'It does not answer.',
        'redis_unreachable' => 'Cannot be checked while Redis is not answering.',
        'processes' => 'Processes running: :count',
        'worker_gone' => 'No process is running. Alerts, question checks and daily jobs are waiting.',
        'classifier_gone' => 'No process is running. New messages are not being classified.',
        'scheduler_gone' => 'It is not running. Daily jobs are not being started.',
        'job_late' => 'A job is late.',
        'job_started' => ':job: last started :ago',
        'job_waiting' => ':job: not started yet',
        'tasks_failed' => ':queue: failed tasks kept for review: :count',
        'tasks_waiting' => ':queue: waiting: :count, oldest :duration',
        'model_silent' => 'The model does not answer. New messages wait to be classified.',
        'calls_paused' => 'Calls to the model kept failing and are paused for a moment.',
        'call_stuck' => 'One call has been running for :duration.',
        'no_token' => 'No bot token is set.',
        'token_refused' => "Telegram refused the bot's token.",
        'telegram_silent' => 'Telegram does not answer. The bot may still be fine.',
        'stood_down' => 'The bot stopped itself, because another copy uses its token.',
        'never_polled' => 'The bot has never asked Telegram for messages.',
        'last_poll' => 'Last asked Telegram :ago',
        'not_admin' => 'Groups where the bot is not an administrator: :count',
        'updates_waiting' => 'Messages waiting to be processed: :count, oldest :duration',
        'ingress_gone' => 'It does not answer. The channels keep their messages and send them again.',
        'ingress_cannot_store' => 'It cannot store what arrives. The channels will send it again later.',
        'channels_open' => 'Channels open: :count',
        'no_channel_open' => 'No channel is open yet.',
        'signatures_refused' => 'Refused in the last hour because the signature was wrong: :count',
        'unreadable_refused' => 'Refused in the last hour although the signature was right, because it could not be read: :count',
        'last_delivery' => 'Last delivery stored :ago',
        'events_waiting' => 'Channel messages waiting to be processed: :count, oldest :duration',
        'events_failed' => 'Channel messages that could not be processed: :count',
        'events_unroutable' => 'Channel messages for a number that is not registered here: :count',
        'sends_waiting' => 'Replies waiting to be sent: :count, oldest :duration',
        'sends_unconfirmed' => 'Replies not confirmed in the last 24 hours: :count',
        'secrets_unreadable' => 'Secrets that their service cannot open: :count',
        'tokens_ending' => 'Access tokens that end within 14 days: :count',
        'accounts_blocked' => 'WhatsApp accounts blocked by Meta: :count',
        'app_secrets_wrong' => 'Meta apps whose secret Meta does not accept: :count',
        'apps_over_limit' => 'Meta apps over their limit: :count',
        'replies_deferred' => "Replies that wait because of WhatsApp's limits: :count",
        'messages_unreadable' => 'Messages that could not be read in the last 7 days: :count',
        'files_gone' => 'No process is running. Files of customers are waiting.',
        'files_waiting' => 'Files waiting: :count, oldest :duration',
        'files_lost' => 'Files that could not be fetched in the last 7 days: :count',
        'disk_low' => 'The disk is nearly full. Files wait, messages do not.',
        'unknown_server' => 'Files that wait because Meta names a server that we do not know: :count',
    ];

    public static function part(string $part): string
    {
        return self::word(self::PARTS, $part);
    }

    public static function state(string $state): string
    {
        return self::word(self::STATES, $state);
    }

    /**
     * The worst word of a report (H2). A word this panel does not know counts as the worst, so a newer API is never read
     * as "Working".
     *
     * @param  iterable<string>  $states
     */
    public static function worst(iterable $states): string
    {
        $order = array_keys(self::STATES);
        $worst = $order[0];
        foreach ($states as $state) {
            if (! in_array($state, $order, true)) {
                return $state;
            }
            if (array_search($state, $order, true) > array_search($worst, $order, true)) {
                $worst = $state;
            }
        }

        return $worst;
    }

    /**
     * One note as a sentence. Its ages were measured at the check, so ":ago" counts from there.
     *
     * @param  array<string, mixed>  $note
     */
    public static function of(array $note, CarbonInterface $checkedAt): string
    {
        $code = (string) ($note['code'] ?? '');
        $sentence = self::SENTENCES[$code] ?? null;
        if ($sentence === null) {
            return $code;
        }

        return __($sentence, [
            'count' => (string) ($note['count'] ?? 0),
            'queue' => self::word(self::QUEUES, (string) ($note['queue'] ?? '')),
            'job' => self::word(self::JOBS, (string) ($note['job'] ?? '')),
            'ago' => $checkedAt->copy()->subSeconds((int) ($note['age_s'] ?? 0))->diffForHumans(),
            'duration' => IncidentDisplay::humanDuration((float) ($note['oldest_s'] ?? $note['age_s'] ?? 0)),
        ]);
    }

    /** @param array<string, string> $words */
    private static function word(array $words, string $code): string
    {
        return isset($words[$code]) ? __($words[$code]) : $code;
    }
}
