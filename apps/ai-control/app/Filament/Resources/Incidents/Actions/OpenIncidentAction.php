<?php

namespace App\Filament\Resources\Incidents\Actions;

use App\Models\ModerationIncident;
use App\Models\TelegramMessage;
use App\Models\User;
use Closure;
use Filament\Actions\Action;
use Filament\Forms\Components\Select;
use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Str;
use App\Support\Permission;

/**
 * One reusable action, two entry points (`control-panel-incidents.md` §2): the Incidents list's
 * header action asks for the message too; the Live Attention Queue's row action already has it
 * from the item's own anchor (FR-072, D-TG-125). Both call the same guarded write,
 * `ModerationIncident::openOn`.
 */
class OpenIncidentAction
{
    /** `ck_incident_category` (`data-model.md` §1, D-TG-101), exactly. */
    private const CATEGORIES = [
        'SPAM_OR_AD' => 'Spam or ad',
        'ABUSE' => 'Abuse',
        'OTHER' => 'Other',
    ];

    /** `ck_incident_severity`, exactly. */
    private const SEVERITIES = [
        'low' => 'Low',
        'medium' => 'Medium',
        'high' => 'High',
    ];

    public static function forList(): Action
    {
        return Action::make('open_incident')
            ->label(__('Open incident'))
            ->authorize(Permission::IncidentsOpen)
            ->schema([
                Select::make('telegram_message_id')
                    ->label(__('Message'))
                    ->helperText(
                        __('Only messages that are not service messages and do not already anchor an incident are listed.')
                    )
                    ->options(fn (): array => self::openableMessageOptions())
                    ->searchable()
                    ->required()
                    ->rule(fn (): Closure => self::messageValidationRule()),
                self::categorySelect(),
                self::severitySelect(),
            ])
            ->action(function (array $data): void {
                $message = TelegramMessage::findOrFail($data['telegram_message_id']);
                self::open($message, $data['category'], $data['severity']);
            });
    }

    public static function forQueueRow(): Action
    {
        return Action::make('open_incident')
            ->label(__('Open incident'))
            ->authorize(Permission::IncidentsOpen)
            ->schema([
                self::categorySelect(),
                self::severitySelect(),
            ])
            ->action(function (array $data, $record): void {
                self::open($record->anchorMessage(), $data['category'], $data['severity']);
            });
    }

    /**
     * The Possible Violations page's own row action (`control-panel-classification.md` §3 V2):
     * the same category/severity form as `forQueueRow()`, but on one of `ClassificationMetrics`'
     * own C4 rows (a plain array, not an Eloquent model — the page's table reads its records
     * straight from that quoted SQL) and recorded as list-prompted
     * (`promptedByClassificationId: $row['id']`) rather than independent.
     */
    public static function forPossibleViolationRow(): Action
    {
        return Action::make('flag_message')
            ->label(__('Flag message'))
            ->authorize(Permission::IncidentsOpen)
            ->schema([
                self::categorySelect(),
                self::severitySelect(),
            ])
            ->action(function (array $data, $record): void {
                $message = TelegramMessage::query()
                    ->where('telegram_chat_id', $record['telegram_chat_id'])
                    ->where('message_id', $record['telegram_message_id'])
                    ->first();
                self::open($message, $data['category'], $data['severity'], (int) $record['id']);
            });
    }

    private static function categorySelect(): Select
    {
        return Select::make('category')->label(__('Category'))->options(array_map(__(...), self::CATEGORIES))->required();
    }

    private static function severitySelect(): Select
    {
        return Select::make('severity')->label(__('Severity'))->options(array_map(__(...), self::SEVERITIES))->required();
    }

    private static function open(
        ?TelegramMessage $message,
        string $category,
        string $severity,
        ?int $promptedByClassificationId = null,
    ): void {
        if ($message === null) {
            return;
        }
        /** @var User $user */
        $user = Auth::user();
        ModerationIncident::openOn($message, $category, $severity, $user, $promptedByClassificationId);
    }

    /**
     * P7: recent messages in measured groups that are not service messages and do not already
     * anchor an incident — excluded by the composite `(telegram_chat_id, message_id)`, never
     * `message_id` alone (research Finding 2, D-TG-71 applies unchanged).
     *
     * @return array<int, string>
     */
    public static function openableMessageOptions(): array
    {
        return TelegramMessage::query()
            ->where('is_service', false)
            ->whereNotExists(function ($query): void {
                $query->selectRaw('1')
                    ->from('moderation_incidents')
                    ->whereColumn(
                        'moderation_incidents.telegram_chat_id',
                        'telegram_messages.telegram_chat_id'
                    )
                    ->whereColumn(
                        'moderation_incidents.telegram_message_id',
                        'telegram_messages.message_id'
                    );
            })
            ->orderByDesc('sent_at')
            ->limit(200)
            ->get()
            ->mapWithKeys(fn (TelegramMessage $message): array => [
                $message->id => sprintf(
                    '#%d — %s',
                    $message->message_id,
                    Str::limit($message->original_text ?? __('(text removed)'), 60),
                ),
            ])
            ->all();
    }

    /**
     * A validation rule re-checking both exclusions at submit — `uq_incident_anchor` is the
     * backstop either way (P7).
     */
    private static function messageValidationRule(): Closure
    {
        return function (string $attribute, $value, Closure $fail): void {
            $message = TelegramMessage::find($value);
            if ($message === null) {
                $fail(__('That message no longer exists.'));

                return;
            }
            if ($message->is_service) {
                $fail(__('Service messages cannot be flagged.'));

                return;
            }
            $alreadyAnchors = ModerationIncident::query()
                ->where('telegram_chat_id', $message->telegram_chat_id)
                ->where('telegram_message_id', $message->message_id)
                ->exists();
            if ($alreadyAnchors) {
                $fail(__('This message already anchors an incident.'));
            }
        };
    }
}
