import { BASE_PATH } from './context'
import { TrustApp } from './TrustApp'

export const route = { path: `${BASE_PATH.slice(1)}/*`, element: <TrustApp /> }

export const navItem = {
  label: 'Trust by Design',
  order: 10,
  description: 'Gap analysis of organizational AI policies against a master control set',
}
