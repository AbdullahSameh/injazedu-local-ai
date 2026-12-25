{{--
    One sampled burst (DE-M1a, contracts/labelling.md B): roles, minutes and text, and nothing else. `$burst` is an
    `App\Support\LabelBurst`. Text is escaped, keeps its line breaks and its own direction, and its links stay plain text.
--}}
@php
    $parts = array_filter([
        ['heading' => __('What was said before'), 'messages' => $burst->earlier, 'chosen' => false],
        ['heading' => __('It replies to'), 'messages' => $burst->repliedTo, 'chosen' => false],
        ['heading' => __('The messages to label'), 'messages' => $burst->messages, 'chosen' => true],
    ], fn (array $part): bool => $part['messages'] !== []);
@endphp
<div style="display: grid; gap: 1.5rem;">
    @foreach ($parts as $part)
        <section>
            <h3 style="font-weight: 600; margin-block-end: 0.5rem;">{{ $part['heading'] }}</h3>
            <div style="display: grid; gap: 0.75rem;">
                @foreach ($part['messages'] as $message)
                    <div @style([
                        'border-inline-start: 3px solid; padding-inline-start: 0.75rem;',
                        'border-color: var(--primary-500);' => $part['chosen'],
                        'border-color: var(--gray-300); opacity: 0.85;' => ! $part['chosen'],
                    ])>
                        <div style="font-size: 0.8125rem; opacity: 0.75;">
                            {{ $message['role'] }}@if ($message['minutes'] !== null) · {{ __(':n min before', ['n' => $message['minutes']]) }}@endif
                            @if ($message['note'] !== null) · {{ $message['note'] }}@endif
                        </div>
                        @if ($message['text'] !== null)
                            <div dir="auto" style="white-space: pre-wrap; overflow-wrap: anywhere;">{{ $message['text'] }}</div>
                        @endif
                    </div>
                @endforeach
            </div>
        </section>
    @endforeach
</div>
