{{-- CM-M3 C2…C6: one line of a conversation. What a customer wrote is escaped, and its direction ends with it. --}}
<li class="inbox-item inbox-item-{{ $item->form }}" tabindex="-1" wire:key="{{ $item->key }}" data-item="{{ $item->key }}">
    @if ($item->form === 'event')
        <span data-event>{{ $item->word }}</span>
    @else
        @if ($item->form === 'note')
            <span class="inbox-quiet">{{ __('Note · only your team sees this') }}</span>
        @endif
        {{-- Whose side it is, is seen. Only a screen reader needs the customer's name at every message. --}}
        <span @class(['inbox-says-it', 'fi-sr-only' => $item->form === 'customer']) data-writer>{{ $item->writer }}</span>
        @if ($item->answersKey !== null)
            <button type="button" class="inbox-answers" dir="auto" data-answers data-goes-to="{{ $item->answersKey }}">{{ $item->answers }}</button>
        @elseif ($item->answers !== null)
            <span class="inbox-answers" dir="auto" data-answers>{{ $item->answers }}</span>
        @endif
        @if ($item->word !== null)
            <span class="inbox-word" data-word>{{ $item->word }}</span>
        @endif
        @if ($item->file !== null)
            @include('filament.inbox.file', ['file' => $item->file])
        @endif
        @if ($item->text !== null)
            <span class="inbox-text" dir="auto" data-text>{{ \App\Support\ShownText::linked($item->text) }}</span>
        @endif
        @if ($item->map !== null)
            <a class="inbox-press" href="{{ $item->map }}" target="_blank" rel="noopener noreferrer" data-map>{{ __('Show on a map') }}</a>
        @endif
    @endif
    @if ($item->reason !== null)
        <span class="inbox-why" data-reason>{{ $item->reason }}</span>
    @endif
    <span class="inbox-foot">
        @if ($item->reaction !== null)
            <span class="inbox-reaction" data-reaction><span class="fi-sr-only">{{ __('Reaction') }}:</span> {{ $item->reaction }}</span>
        @endif
        {{-- E8, E9: what can be done with it here. Of a reply that is "not confirmed", nothing. --}}
        @if ($isHere && $item->form === 'customer' && $whyNot === null)
            <button type="button" class="inbox-press inbox-answers-it" data-answers-it>{{ __('Answer this message') }}</button>
        @elseif ($isHere && $item->state === 'refused' && $item->isOnlyText && $whyNot === null)
            <button type="button" class="inbox-press inbox-does" data-writes-again>{{ __('Write again') }}</button>
        @elseif ($isHere && $item->state === 'queued' && $item->author !== null && ($mayAssign || ($mayReply && $item->author === $person)))
            <button type="button" class="inbox-press inbox-does" data-cancels>{{ __('Cancel this reply') }}</button>
        @endif
        @if ($item->file?->number !== null && ($item->file->mark === null ? $mayReply : $mayClearMarks))
            @include('filament.inbox.menu', ['file' => $item->file])
        @endif
        @unless ($item->saysWhen)
            <time datetime="{{ $item->at->toIso8601String() }}">{{ $item->at->format('H:i') }}</time>
        @endunless
        @if ($item->state !== null)
            <span class="inbox-state inbox-state-{{ $item->state }}"><span data-state>{{ __(\App\Support\ReplyResult::STATES[$item->state]) }}</span>@if ($item->since !== null) <span data-since>{{ $item->since }}</span>@endif</span>
        @endif
    </span>
</li>
