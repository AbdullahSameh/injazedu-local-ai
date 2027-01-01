{{-- CM-M3 F4: one conversation in the list. What a customer wrote is escaped, and its direction ends with it. --}}
<a class="inbox-row" href="{{ $address($row->id) }}" wire:click.prevent="$set('conversation', '{{ $row->id }}')" data-row="{{ $row->id }}"
    @if ($isChosen) aria-current="true" @endif>
    <span class="inbox-row-first">
        <bdi class="inbox-name" data-name>{{ $row->name }}</bdi>
        @if ($row->isNew)
            <span class="inbox-dot"><span class="fi-sr-only">{{ __('New message') }}</span></span>
        @endif
        @if ($row->waitsSince)
            {{-- The browser counts from this time. Another time is another element, so that what it wrote is not kept. --}}
            <time class="inbox-waits" datetime="{{ $row->waitsSince->toIso8601String() }}" data-waits="{{ __('waits :time') }}" wire:ignore
                wire:key="waits-{{ $row->id }}-{{ $row->waitsSince->getTimestamp() }}"></time>
        @elseif ($row->isOpen)
            <span class="inbox-answered">{{ __('answered') }}</span>
        @endif
    </span>
    <span class="inbox-line" data-line>
        @if ($row->writer)
            <span class="inbox-writer">{{ $row->writer }}</span>
        @endif
        <bdi>{{ $row->line }}</bdi>
    </span>
    @if ($row->sign || $row->labels || $row->number || ($withHolder && $row->holder))
        <span class="inbox-row-last">
            @if ($row->sign)
                <x-filament::badge size="xs" :color="\App\Support\ReplyResult::COLORS[$row->sign]" data-sign>{{ __(\App\Support\InboxWords::SIGNS[$row->sign]) }}</x-filament::badge>
            @endif
            @if ($withHolder && $row->holder)
                <span class="inbox-holder">{{ $row->holder }}</span>
            @endif
            @if ($row->number)
                <bdi class="inbox-number">{{ $row->number }}</bdi>
            @endif
            @foreach ($row->labels as $label)
                <bdi class="inbox-label inbox-label-{{ $label->color }}">{{ $label->name }}</bdi>
            @endforeach
        </span>
    @endif
</a>
