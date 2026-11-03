(() => {
    const grid = document.getElementById('inlineCards');
    const heading = document.getElementById('deckHeading');
    const count = document.getElementById('deckCount');
    const previous = document.getElementById('previousCard');
    const next = document.getElementById('nextCard');
    const status = document.getElementById('generationStatus');
    const topicSelector = document.getElementById('studyTopic');
    const deleteButton = document.getElementById('deleteTopic');
    const deleteDialog = document.getElementById('deleteTopicDialog');
    const confirmDelete = document.getElementById('confirmTopicDelete');
    const cancelDelete = document.getElementById('cancelTopicDelete');
    let deleting = false;
    let pendingTopic = '';
    let allCards = JSON.parse(document.getElementById('initialCards').textContent);
    let cards = [];
    let current = 0;

    function updateNavigation() {
        count.textContent = cards.length ? `Card ${current + 1} of ${cards.length}` : 'No cards yet';
        previous.disabled = current === 0 || !cards.length;
        next.disabled = current >= cards.length - 1;
    }

    function moveTo(index) {
        if (index < 0 || index >= cards.length) return;
        current = index;
        const button = grid.children[index];
        button.focus({preventScroll: true});
        button.scrollIntoView({block: 'center', behavior: 'instant'});
        updateNavigation();
    }

    function renderCards(deck, title) {
        cards = deck;
        current = 0;
        heading.textContent = title;
        grid.replaceChildren();
        if (!cards.length) {
            const empty = document.createElement('p');
            empty.className = 'no-cards';
            empty.textContent = 'Enter a topic above to generate your first set of flashcards.';
            grid.append(empty);
        }
        cards.forEach((card, index) => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'inline-card';
            button.setAttribute('aria-pressed', 'false');
            const label = document.createElement('span');
            label.className = 'card-label';
            const content = document.createElement('span');
            content.className = 'card-copy';
            const hint = document.createElement('span');
            hint.className = 'card-hint';
            let flipped = false;
            const paint = () => {
                label.textContent = `Card ${index + 1} · ${flipped ? 'Answer' : 'Question'}`;
                content.textContent = flipped ? card.answer : card.question;
                hint.textContent = flipped ? 'Flip to question' : 'Flip to answer';
                button.classList.toggle('is-flipped', flipped);
                button.setAttribute('aria-pressed', String(flipped));
            };
            button.append(label, content, hint);
            button.addEventListener('click', () => { flipped = !flipped; paint(); });
            button.addEventListener('focus', () => { current = index; updateNavigation(); });
            button.addEventListener('keydown', event => {
                if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
                    event.preventDefault();
                    moveTo(index + (event.key === 'ArrowRight' ? 1 : -1));
                }
            });
            paint();
            grid.append(button);
        });
        updateNavigation();
    }

    previous.addEventListener('click', () => moveTo(current - 1));
    next.addEventListener('click', () => moveTo(current + 1));
    function showSelectedTopic() {
        const selected = topicSelector.value;
        deleteButton.disabled = !selected || deleting || document.querySelector('.ai-generate-btn').disabled;
        const deck = selected === '' ? allCards : allCards.filter(card => card.topic === selected);
        renderCards(deck, `${selected || 'All saved topics'} — ${deck.length} flashcards`);
        try { sessionStorage.setItem(topicSelector.dataset.storageKey, selected); } catch (_) { /* Storage may be disabled. */ }
    }

    function updateTopics(preferred) {
        const groups = new Map();
        allCards.forEach(card => groups.set(card.topic, (groups.get(card.topic) || 0) + 1));
        topicSelector.replaceChildren(new Option(`All topics (${allCards.length} cards)`, ''));
        groups.forEach((total, topic) => topicSelector.add(new Option(`${topic} (${total} ${total === 1 ? 'card' : 'cards'})`, topic)));
        topicSelector.disabled = !allCards.length;
        topicSelector.value = preferred === '' || groups.has(preferred) ? preferred : (groups.keys().next().value || '');
        showSelectedTopic();
    }

    topicSelector.addEventListener('change', () => {
        status.textContent = '';
        showSelectedTopic();
    });
    let rememberedTopic;
    try { rememberedTopic = sessionStorage.getItem(topicSelector.dataset.storageKey) ?? undefined; } catch (_) { /* Use the newest topic. */ }
    updateTopics(rememberedTopic);

    deleteButton.addEventListener('click', () => {
        pendingTopic = topicSelector.value;
        if (!pendingTopic || deleting) return;
        const total = allCards.filter(card => card.topic === pendingTopic).length;
        document.getElementById('deleteTopicDescription').textContent = `Delete “${pendingTopic}” and all ${total} saved flashcards in this topic?`;
        document.getElementById('deleteTopicError').textContent = '';
        deleteDialog.showModal();
        cancelDelete.focus();
    });
    cancelDelete.addEventListener('click', () => deleteDialog.close());
    deleteDialog.addEventListener('cancel', event => { if (deleting) event.preventDefault(); });
    confirmDelete.addEventListener('click', async () => {
        if (deleting || !pendingTopic) return;
        deleting = true;
        confirmDelete.disabled = cancelDelete.disabled = deleteButton.disabled = topicSelector.disabled = true;
        const generate = document.querySelector('.ai-generate-btn');
        generate.disabled = true;
        confirmDelete.textContent = 'Deleting…';
        try {
            const response = await fetch('/delete-topic', {
                method: 'POST',
                headers: {'Content-Type': 'application/json', 'X-CSRF-Token': deleteDialog.dataset.csrf},
                body: JSON.stringify({topic: pendingTopic, confirmed: true})
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || 'Could not delete the topic. Please try again.');
            allCards = allCards.filter(card => card.topic !== pendingTopic);
            updateTopics(undefined);
            document.getElementById('topicActionStatus').textContent = `Deleted “${pendingTopic}” and ${data.deleted_count} flashcards.`;
            status.textContent = '';
            deleteDialog.close();
            if (allCards.length) topicSelector.focus();
            else document.getElementById('topicInput').focus();
        } catch (failure) {
            document.getElementById('deleteTopicError').textContent = failure.message || 'Could not delete the topic. Please try again.';
        } finally {
            deleting = false;
            generate.disabled = false;
            confirmDelete.disabled = cancelDelete.disabled = false;
            topicSelector.disabled = !allCards.length;
            deleteButton.disabled = !topicSelector.value;
            confirmDelete.textContent = 'Delete topic and cards';
        }
    });

    window.generateFlashcards = async function () {
        const topic = document.getElementById('topicInput').value.trim();
        const loading = document.querySelector('.loading');
        const error = document.querySelector('.error-message');
        const generate = document.querySelector('.ai-generate-btn');
        if (generate.disabled) return;
        error.style.display = 'none';
        if (!topic) {
            error.textContent = 'Enter a topic to generate flashcards.';
            error.style.display = 'block';
            return;
        }
        generate.disabled = true;
        deleteButton.disabled = true;
        loading.style.display = 'block';
        status.textContent = '';
        try {
            const response = await fetch('/generate-flashcards', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({topic})
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || 'Generation failed. Please try again.');
            if (!Array.isArray(data.flashcards) || !data.flashcards.length ||
                data.flashcards.some(card => typeof card.question !== 'string' || typeof card.answer !== 'string')) {
                throw new Error('No valid flashcards returned. Please try again.');
            }
            const savedTopic = data.topic || topic;
            allCards = data.flashcards.map(card => ({...card, topic: savedTopic})).concat(allCards);
            updateTopics(savedTopic);
            status.textContent = `${data.flashcards.length} cards ready. Select any card to flip it.`;
            heading.focus({preventScroll: true});
            heading.scrollIntoView({block: 'start', behavior: 'instant'});
        } catch (failure) {
            error.textContent = failure.message || 'Could not generate cards. Please try again.';
            error.style.display = 'block';
        } finally {
            generate.disabled = false;
            deleteButton.disabled = !topicSelector.value;
            loading.style.display = 'none';
        }
    };
})();
