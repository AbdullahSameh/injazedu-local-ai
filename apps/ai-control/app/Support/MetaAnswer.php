<?php

namespace App\Support;

use App\Models\MetaConnectionState;
use App\Models\MetaQuestion;
use App\Models\WhatsappAccount;
use Illuminate\Support\Carbon;
use Illuminate\Support\Collection;

/**
 * What Meta says about an account through one connection, for a page (CM-M2, 023 contracts/channels-panel.md R2, W2). The worker
 * has stored codes, and this chooses their words. An answer to a former token, or about a former ID, is none.
 */
final readonly class MetaAnswer
{
    /** The database confirms an account only by an answer of this age (FR-1504). */
    private const FRESH_S = 900;

    private function __construct(
        public ?MetaConnectionState $state,
        /** Somebody has asked, and the answer is on its way. */
        public bool $asking,
        /** The last clear answer. */
        public ?string $code,
        /** @var list<string> */
        private array $details,
        private ?string $tried,
        private ?Carbon $triedAt,
    ) {}

    /** @param Collection<int, MetaQuestion> $questions of this connection: those that wait, and the last answered one */
    public static function of(WhatsappAccount $account, ?int $tokenSecretId, ?MetaConnectionState $state, Collection $questions): self
    {
        $counts = $state?->code !== null && $tokenSecretId !== null && $state->secret_id === $tokenSecretId && $state->waba_id === $account->waba_id;
        $last = $questions->where('kind', MetaQuestion::CONNECTION)->whereNotNull('answered_at')->sortByDesc('answered_at')->first();
        [$tried, $triedAt] = match (true) {
            $state !== null && $state->tried_code !== $state->code && ($state->answered_at === null || $state->tried_at > $state->answered_at) => [$state->tried_code, $state->tried_at],
            default => [null, null],
        };
        if ($last !== null && in_array($last->code, MetaQuestion::NOT_ASKED, true) && ($state === null || $last->answered_at > $state->tried_at)) {
            [$tried, $triedAt] = [$last->code, $last->answered_at];
        }

        return new self($state, $questions->contains(fn (MetaQuestion $question): bool => $question->isBeingAsked()), $counts ? $state->code : null,
            $last?->code === 'missing_permission' ? $last->detailList() : [], $tried, $triedAt);
    }

    public function text(): string
    {
        return $this->code === null ? __('Not asked yet') : MetaWords::found($this->code, $this->details);
    }

    public function isGood(): bool
    {
        return $this->code === 'ok';
    }

    /** C3: good enough for connecting the account now. */
    public function confirms(): bool
    {
        return $this->isGood() && $this->state->answered_at->diffInSeconds(now(), false) < self::FRESH_S;
    }

    public function ago(): ?string
    {
        return $this->code === null ? null : $this->state->answered_at->diffForHumans();
    }

    /** The last try, if it brought no answer. What Meta said before that still counts. */
    public function lastTry(): ?string
    {
        return match ($this->tried) {
            null => null,
            'no_answer' => __('Meta did not answer the last question, :ago.', ['ago' => $this->triedAt->diffForHumans()]),
            default => MetaWords::found($this->tried),
        };
    }

    /** B1: Meta's word, which no button takes away. */
    public function isBlocked(): bool
    {
        return $this->state?->blocked_reason !== null;
    }

    public function isSubscribed(): bool
    {
        return (bool) $this->state?->subscribed;
    }
}
