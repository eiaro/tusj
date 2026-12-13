import { mount } from 'svelte'
import './app.css'
import Access from './Access.svelte'

export default mount(Access, { target: document.getElementById('app') })
