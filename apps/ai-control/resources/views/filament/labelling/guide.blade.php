{{--
    The labelling guide (DE-M1a, Q3): open on a person's first visit of a session, closed afterwards. `wire:ignore` keeps it as
    the person left it while the page updates. The text is `App\Support\LabellingGuide`'s own, never a person's input.
--}}
<div wire:ignore>
    <details @if ($open) open @endif>
        <summary style="cursor: pointer; font-weight: 600;">{{ __('How to label') }}</summary>
        <div class="fi-prose" style="margin-block-start: 1rem;">{{ \App\Support\LabellingGuide::html() }}</div>
    </details>
</div>
